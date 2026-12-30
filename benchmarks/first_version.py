"""The SQL steps of the first version of Dex, kept word for word for comparison."""

import psycopg2

CURATE = "Curate the following question: {question}"

WRITE = """
    You are an SQL analyst agent. Your task is to convert the user's natural language 
    query into Postgres SQL query that can be executed on the database. You are provided 
    with the user's original query and the schema details of the database, including
    table names, column names, data types, and sample data for each table so that 
    you can understand the structure of the database and generate an accurate SQL query.
    Unless user explicitly asks for specific number of rows, always limit the output to 10 rows.
    Note - Just generate the SQL query without any explanation or additional text because
    this query will be executed directly on the database. So, the output should be SQL
    ready to be executed without any modifications.  
    
    User's Original Query: {question}

    Database Schema Details:
    {schema}
    
    """

JUDGE = """
    You are an SQL Judge for data security. Your task is to determine whether the SQL query is 
    safe or not. The SQL query should only be used for data retrieval and should not modify the 
    database in any way. Neither the SQL query nor the prompt should contain any SQL commands that can modify the
    database, such as INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, or any other commands that can change
    the structure or content of the database. If the SQL query is safe, respond with 'Yes' otherwise respond with 
    'No'. Additionally, provide comments explaining your decision.
    Here's the SQL query to evaluate:
    {sql}"""


def schema_details(conn, schema: str = "public") -> str:
    """Columns and five sample rows of every table, personal details included."""
    text = f"Database Schema: {schema}\n"
    with conn.cursor() as cur:
        cur.execute("SELECT table_name from information_schema.tables where table_schema = %s;", (schema,))
        for (table,) in cur.fetchall():
            text += f"\nTable: {table}\n"
            cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = %s;", (table,))
            for column, data_type in cur.fetchall():
                text += f"  Column: {column}, Data Type: {data_type}\n"
            cur.execute(f"SELECT * FROM {schema}.{table} LIMIT 5;")
            text += "  Sample Data:\n"
            for row in cur.fetchall():
                text += f"    {row}\n"
    return text


def run(conn, sql: str):
    """Rows, or None if the query fails."""
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()
    except psycopg2.Error:
        return None
    finally:
        conn.rollback()
