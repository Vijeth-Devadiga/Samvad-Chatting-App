"""
Management command: generate_keys

Creates an RSA-2048 key pair under samvad-backend/keys/ for JWT signing.
Run once during initial setup or when rotating keys.

    python manage.py generate_keys
"""
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Generate RSA key pair for JWT signing."

    def add_arguments(self, parser):
        parser.add_argument(
            "--key-dir",
            default="keys",
            help="Directory to write jwt_private.pem and jwt_public.pem (relative to project root).",
        )
        parser.add_argument(
            "--key-size",
            type=int,
            default=2048,
            help="RSA key size in bits (default: 2048).",
        )

    def handle(self, *args, **options):
        key_dir = Path(options["key_dir"])
        key_dir.mkdir(parents=True, exist_ok=True)

        private_path = key_dir / "jwt_private.pem"
        public_path = key_dir / "jwt_public.pem"

        if private_path.exists() and not options.get("verbosity", 1) == 0:
            self.stdout.write(
                self.style.WARNING(
                    f"Key pair already exists at {key_dir}. Delete and re-run to rotate."
                )
            )
            return

        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=options["key_size"],
        )

        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )

        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

        private_path.write_bytes(private_pem)
        private_path.chmod(0o600)  # owner read-only

        public_path.write_bytes(public_pem)
        public_path.chmod(0o644)

        self.stdout.write(self.style.SUCCESS(f"Key pair written to {key_dir}/"))
        self.stdout.write(f"  Private: {private_path}")
        self.stdout.write(f"  Public : {public_path}")
        self.stdout.write(
            self.style.WARNING("Keep jwt_private.pem secret! Never commit it to version control.")
        )
