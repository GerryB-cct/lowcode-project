import sqlite3


def add_member(name, tags=None):
    if tags is None:
        tags = []
    tags.append("new")
    return {"name": name, "tags": tags}


def find_member(db_path, name):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT * FROM members WHERE name = ?",
            (name,),
        ).fetchall()


def average_score(scores):
    try:
        total = sum(scores)
        return total / len(scores)
    except ZeroDivisionError:
        return 0
