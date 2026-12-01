# OrderShed Floor = Odoo 20 Community + the Python packages our OCA modules need.
# The same image runs on a laptop, on staging and in production.
FROM odoo:20.0
USER root
COPY requirements-oca.txt /tmp/requirements-oca.txt
RUN pip3 install --no-cache-dir --break-system-packages -r /tmp/requirements-oca.txt
USER odoo
