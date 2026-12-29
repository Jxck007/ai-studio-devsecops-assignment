"""Create the synthetic (fictional) test users. Tokens come from the environment and are
never written to the repository; only their SHA-256 digests are stored in the database."""
import hashlib
import hmac
import os

from .db import tx


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def loadtest_token(seed: str, i: int) -> str:
    return "lt_" + hmac.new(seed.encode(), str(i).encode(), hashlib.sha256).hexdigest()[:32]


def upsert(cur, email: str, token: str, role: str, credits: int) -> None:
    cur.execute(
        "INSERT INTO users (email, api_token_sha256, role, credits_balance) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (email) DO UPDATE SET api_token_sha256 = EXCLUDED.api_token_sha256, role = EXCLUDED.role",
        (email, digest(token), role, credits),
    )


def main() -> None:
    fixed = [
        ("alice@example.test", os.environ["ALICE_TOKEN"], "user", 100),
        ("bob@example.test", os.environ["BOB_TOKEN"], "user", 100),
        ("admin@example.test", os.environ["ADMIN_TOKEN"], "admin", 0),
        ("probe@example.test", os.environ["PROBE_TOKEN"], "probe", 0),
    ]
    seed = os.environ.get("LOADTEST_TOKEN_SEED")
    n = int(os.getenv("LOADTEST_USERS", "50"))
    with tx() as cur:
        for email, token, role, credits in fixed:
            upsert(cur, email, token, role, credits)
        if seed:
            for i in range(n):
                upsert(cur, f"loadtest-{i:02d}@example.test", loadtest_token(seed, i), "user", 100000)
    print(f"seeded {len(fixed)} fixed users and {n if seed else 0} load-test users (all fictional)")


if __name__ == "__main__":
    main()
