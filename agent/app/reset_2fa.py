"""Lost phone and recovery codes: docker exec potarr-agent python -m app.reset_2fa
then: docker restart potarr-agent"""
from .config import Settings


def main():
    Settings().update({"ui": {"totp_on": False, "totp_secret": "", "totp_recovery": [], "totp_last": 0}})
    print("2FA off, now restart the agent / double authentification désactivée, redémarre maintenant l'agent :\n"
          "docker restart potarr-agent")


if __name__ == "__main__":
    main()
