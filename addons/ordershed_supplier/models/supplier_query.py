"""Questions suppliers ask on a job before quoting, and our answers.

A supplier sees its own questions, plus answers we chose to share with everyone on the job. Shared
answers never say who asked. The team is told when a question comes in, and the supplier gets the
answer by email.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html_escape


class SupplierQuery(models.Model):
    _name = "os.supplier.query"
    _description = "Supplier question on a job"
    _order = "create_date desc, id desc"

    job_id = fields.Many2one("os.supplier.job", required=True, ondelete="cascade", index=True)
    supplier_id = fields.Many2one("res.partner", "Asked by", required=True, index=True)
    asked_by_user_id = fields.Many2one("res.users", "Person", readonly=True)
    question = fields.Text(required=True)
    answer = fields.Text()
    shared = fields.Boolean("Share answer with all suppliers on this job", default=True,
                            help="Others see the question and answer, never who asked.")
    state = fields.Selection([("open", "Waiting for answer"), ("answered", "Answered")], default="open",
                             required=True, index=True)
    answered_by_id = fields.Many2one("res.users", readonly=True)
    answered_on = fields.Datetime(readonly=True)
    company_id = fields.Many2one(related="job_id.company_id", store=True)

    def action_answer(self):
        for q in self:
            if not (q.answer or "").strip():
                raise UserError("Write the answer first.")
            q.write({"state": "answered", "answered_by_id": self.env.user.id, "answered_on": fields.Datetime.now()})
            q._send_answer()
        return True

    def _send_answer(self):
        self.ensure_one()
        to = self.asked_by_user_id.partner_id.email or self.supplier_id.email
        if not to or self.job_id.is_sample:
            return
        base = self.get_base_url()
        body = (
            "<p>Hello,</p><p>Your question on job <b>%s</b> (%s) has an answer.</p>"
            "<p><b>You asked:</b><br/>%s</p><p><b>Our answer:</b><br/>%s</p>"
            '<p><a href="%s/my/jobs/%s">Open the job</a> to quote.</p><p>OrderShed</p>'
        ) % (html_escape(self.job_id.name), html_escape(self.job_id.title),
             html_escape(self.question).replace("\n", "<br/>"), html_escape(self.answer).replace("\n", "<br/>"),
             base, self.job_id.id)
        self.env["mail.mail"].sudo().create({
            "subject": "Answer to your question on %s" % self.job_id.name,
            "email_to": to, "body_html": body, "auto_delete": False,
        })


class SupplierJob(models.Model):
    _inherit = "os.supplier.job"

    query_ids = fields.One2many("os.supplier.query", "job_id", "Supplier questions")
    open_query_count = fields.Integer("Open questions", compute="_compute_open_query_count")

    @api.depends("query_ids.state")
    def _compute_open_query_count(self):
        for job in self:
            job.open_query_count = len(job.query_ids.filtered(lambda q: q.state == "open"))

    def queries_for(self, company):
        """What one supplier sees: its own questions, and shared answers from everyone."""
        self.ensure_one()
        return self.query_ids.filtered(
            lambda q: q.supplier_id == company or (q.shared and q.state == "answered")).sorted("create_date")

    def ask(self, company, user, text):
        self.ensure_one()
        text = (text or "").strip()[:2000]
        if not text:
            return False
        if self.state != "open":
            raise UserError("Questions close when the job stops taking quotes.")
        q = self.env["os.supplier.query"].sudo().create({
            "job_id": self.id, "supplier_id": company.id, "asked_by_user_id": user.id, "question": text})
        if not self.is_sample:
            self.sudo().message_post(
                body="Question from %s: %s" % (company.name, text),
                message_type="comment", subtype_xmlid="mail.mt_comment")
        return q
