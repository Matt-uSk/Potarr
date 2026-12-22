"""Lost phone and recovery codes: docker exec potarr-server python -m app.reset_2fa <username>"""
import sys

from . import db


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    db.init()
    conn = db.connect()
    cur = conn.execute("UPDATE users SET totp_secret=NULL, totp_recovery=NULL, totp_pending=NULL, totp_last=0 "
                       "WHERE username=?", (sys.argv[1],))
    conn.commit()
    print("2FA off / double authentification désactivée." if cur.rowcount else "Unknown user / utilisateur inconnu.")


if __name__ == "__main__":
    main()
