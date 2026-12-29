"""Renew DNS-validated certificates and install on both CDNs, including standby."""
import base64
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from urllib.parse import urlencode
from hosting import CONFIG as C, ROOT, bunny, netlify
from app_hosts import bunny_hostnames, certificate_names


def main():
    # State (ACME account and private keys) stays in private S3, never Actions caches/artifacts.
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        archive = root / "state.tar.gz"
        remote = f"s3://{C['certificate_bucket']}/acme-state.tar.gz"
        subprocess.run(["aws", "s3", "cp", remote, str(archive), "--only-show-errors"], check=True)
        with tarfile.open(archive) as bundle:
            bundle.extractall(root / "acme", filter="data")
        acme = root / "acme"
        certdir = acme / "certificates"
        before = (certdir / "www.evolvetech.dev.crt").read_bytes()
        # The challenge goes to both authoritative providers (Bunny and Route 53) through tools/acme_dns.py. App hosts
        # past "off" in hosting.json join the same certificate; adding one needs a forced renewal (force_renewal).
        domains = ["www.evolvetech.dev", "evolvetech.dev", *certificate_names()]
        subprocess.run([os.environ.get("LEGO_BINARY", "lego"), "run", "--path", str(acme),
                        "--email", os.environ["ACME_EMAIL"], "--accept-tos", "--dns", "exec",
                        *(arg for domain in domains for arg in ("--domains", domain))], check=True,
                       env={**os.environ, "EXEC_PATH": str(ROOT / "tools/acme_dns.py")})
        certificate = (certdir / "www.evolvetech.dev.crt").read_bytes()
        # Save renewed keys before deployment so a failed provider upload is retryable.
        with tarfile.open(archive, "w:gz") as bundle:
            for path in acme.iterdir():
                bundle.add(path, arcname=path.name)
        subprocess.run(["aws", "s3", "cp", str(archive), remote, "--sse", "AES256", "--only-show-errors"], check=True)
        # Installing every run also retries a prior interrupted provider update.
        key = (certdir / "www.evolvetech.dev.key").read_bytes()
        def on_bunny(hostname):
            bunny("POST", f"/pullzone/{C['bunny_pull_zone']}/addCertificate", {
                "Hostname": hostname, "Certificate": base64.b64encode(certificate).decode(),
                "CertificateKey": base64.b64encode(key).decode()})
        for hostname in ("www.evolvetech.dev", "evolvetech.dev"):
            on_bunny(hostname)
        # Form body keeps private key out of query strings and access logs.
        netlify("POST", f"/sites/{C['netlify_site']}/ssl", urlencode({
            "certificate": certificate.decode(), "key": key.decode(),
            "ca_certificates": (certdir / "www.evolvetech.dev.issuer.crt").read_text()
        }).encode(), {"Content-Type": "application/x-www-form-urlencoded"})
        # Static app hosts are hostnames of the same Bunny pull zone (the mail host is on Netlify only). They go last,
        # so a missing or broken app hostname never holds back www's certificate on either CDN; failures still fail the run.
        failed = []
        for hostname in bunny_hostnames():
            try:
                on_bunny(hostname)
            except Exception as error:  # RuntimeError from hosting.request (no response body), or a network error
                failed.append(f"{hostname}: {error}")
        if failed:
            raise SystemExit("Certificate installed for www and the bare domain on both CDNs, but not on: " + "; ".join(failed))
        print("Certificates installed on both CDNs;", "renewed." if certificate != before else "not yet due for renewal.")


if __name__ == "__main__":
    main()
