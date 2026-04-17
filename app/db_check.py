import os
from urllib.parse import quote_plus

import psycopg

url = "postgresql://%s:%s@/%s?host=%s" % (
    os.environ["DB_USER"],
    quote_plus(os.environ["DB_PASSWORD"]),
    os.environ["DB_NAME"],
    os.environ["DB_HOST"],
)

print("DB URL:", url)

with psycopg.connect(url) as conn:
    with conn.cursor() as cur:
        cur.execute("select current_database(), current_user")
        print(cur.fetchone())