"""Fixed settings for the tests. Set before the app is imported; no real keys, so nothing external is called."""
import os, tempfile
os.environ.update({'PUBLIC_URL': 'http://testserver', 'INTERNAL_TOKEN': 'i' * 32, 'APP_SECRET': 'test',
                   'DATABASE_URL': 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'test.db')})
for k in ('STRIPE_SECRET_KEY', 'STRIPE_PRICE_SHOP', 'STRIPE_PRICE_AGENCY', 'SES_SMTP_USER', 'SES_SMTP_PASSWORD', 'DM_API_KEY'): os.environ.pop(k, None)
