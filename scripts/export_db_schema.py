import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
import datetime as dt

# -------------------------------------------------------------------
# 1️⃣ Load environment variables
# -------------------------------------------------------------------

load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
engine = create_engine(MYSQL_URL, pool_pre_ping=True)

RUN_TIMESTAMP = dt.datetime.now(dt.timezone.utc).isoformat()
OUTPUT_DIR = "outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)
OUTPUT_PATH = os.path.join(OUTPUT_DIR, f"db_schema_snapshot_{dt.datetime.now().strftime('%Y%m%d')}.sql")

# -------------------------------------------------------------------
# 2️⃣ Connect and extract schema
# -------------------------------------------------------------------

print(f"\n🚀 Exporting full database schema at {RUN_TIMESTAMP}")

with engine.connect() as conn:
    # Get list of all tables
    result = conn.execute(text("SHOW TABLES;"))
    tables = [r[0] for r in result.fetchall()]

    if not tables:
        print("⚠️ No tables found in the database.")
        exit(0)

    schema_lines = []
    schema_lines.append(f"-- Database Schema Snapshot\n-- Generated at: {RUN_TIMESTAMP}\n")
    schema_lines.append(f"-- Database: {os.getenv('MYSQL_DB')}\n\n")

    for table in tables:
        print(f"📄 Extracting schema for table: {table}")
        res = conn.execute(text(f"SHOW CREATE TABLE `{table}`;")).fetchone()
        if res:
            schema_lines.append(f"-- Table: {table}")
            schema_lines.append(res[1])
            schema_lines.append("\n\n")

# -------------------------------------------------------------------
# 3️⃣ Write to file
# -------------------------------------------------------------------

with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
    f.write("\n".join(schema_lines))

print(f"\n✅ Schema export complete.")
print(f"📁 Saved to: {OUTPUT_PATH}")
