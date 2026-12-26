# Email Deliverability Guide: SPF, DKIM & DMARC for Self-Hosted Deployments

When self-hosting the **AI Campus Placement Agent**, transactional notification emails (account verification, password resets, interview reminders, application deadline reminders, and weekly coordinator digests) are dispatched via SMTP using `utils/email_service.py` (`SMTP_SERVER`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `NOTIFICATION_SENDER_EMAIL`).

Without valid **SPF**, **DKIM**, and **DMARC** DNS records for the domain used in `NOTIFICATION_SENDER_EMAIL`, major inbox providers (Gmail, Outlook/Office 365, Yahoo, institutional campus mail) frequently route notifications to **Spam** or reject them outright.

---

## 1. Quick Application Checklist Before Editing DNS

Ensure `.env` matches the sender domain you control:

```env
EMAIL_DELIVERY_DISABLED=false
SMTP_SERVER=smtp.your-provider.com
SMTP_PORT=587
SMTP_USER=your_smtp_username
SMTP_PASSWORD=your_smtp_password
NOTIFICATION_SENDER_EMAIL=notifications@mail.yourcampus.edu
```

> **Tip:** Using a dedicated subdomain such as `mail.yourcampus.edu` or `notifications.yourcampus.edu` isolates transactional reputation from your university or organization's primary corporate mail domain.

---

## 2. SPF (Sender Policy Framework)

**What it does:** An SPF `TXT` record published on your sending domain declares which IP addresses or third-party mail providers are authorized to send email on behalf of that domain.

### Rules & Limits
- Publish **only one** `v=spf1` `TXT` record per hostname/subdomain (multiple `v=spf1` records trigger an automatic `PermError` failure).
- Stay strictly within **10 DNS lookups** across `include:`, `a`, `mx`, `ptr`, and `redirect` mechanisms.
- End your record with `~all` (softfail, safer during initial rollout) or `-all` (hardfail once all legitimate senders are confirmed).

### Common Provider SPF Examples

Replace `mail.yourcampus.edu` with `@` (if sending from your apex domain) or your sender subdomain (e.g. `mail`).

| Provider | DNS Record Type & Host | Value |
| --- | --- | --- |
| **Google Workspace** | `TXT` `@` (or subdomain) | `v=spf1 include:_spf.google.com ~all` |
| **Microsoft 365 / Exchange Online** | `TXT` `@` (or subdomain) | `v=spf1 include:spf.protection.outlook.com -all` |
| **Amazon SES** | `TXT` `mail` (or custom MAIL FROM) | `v=spf1 include:amazonses.com ~all` |
| **SendGrid** | `TXT` `@` (automatic with Domain Auth CNAMEs) | `v=spf1 include:sendgrid.net ~all` |
| **Mailgun** | `TXT` `mail` | `v=spf1 include:mailgun.org ~all` |
| **Postmark** | `TXT` `mail` (Custom Return-Path CNAME preferred) | `v=spf1 include:spf.mtasv.net ~all` |
| **Resend** | `TXT` `send` (managed via `send` subdomain MX + TXT) | `v=spf1 include:amazonses.com ~all` |
| **Self-Hosted VPS / Postfix** | `TXT` `mail` | `v=spf1 ip4:203.0.113.25 ip6:2001:db8::25 -all` |

**Combining two senders safely (one merged record):**

```text
v=spf1 include:_spf.google.com include:amazonses.com ~all
```

---

## 3. DKIM (DomainKeys Identified Mail)

**What it does:** DKIM attaches a cryptographic signature (`DKIM-Signature` header) signed with your private key to every outgoing message. Receiving servers verify the signature against a public key published at `<selector>._domainkey.<your-domain>` in DNS. This proves emails were not altered in transit and unlocks DMARC DKIM alignment.

### Setup by Common Provider

| Provider | Record Type | Example Host | Value / Setup Notes |
| --- | --- | --- | --- |
| **Google Workspace** | `TXT` | `google._domainkey` | Generate a **2048-bit** key in *Admin Console → Apps → Gmail → Authenticate email* (`v=DKIM1; k=rsa; p=MIIBIjAN...`). Wait 24–48h then click **Start authentication**. |
| **Microsoft 365** | `CNAME` (2 records) | `selector1._domainkey`, `selector2._domainkey` | Enable in *Microsoft 365 Defender → Email authentication → DKIM* using the two `CNAME` targets Microsoft provides. |
| **Amazon SES** | `CNAME` (3 records) | `<token>._domainkey` | Enable **Easy DKIM (RSA_2048_BIT)** in SES Verified Identities and publish all 3 `CNAME` records. |
| **SendGrid** | `CNAME` (2 records) | `s1._domainkey`, `s2._domainkey` | Complete *Settings → Sender Authentication → Authenticate Your Domain* so both `s1` and `s2` CNAMEs point to `domainkey.u<id>.wl.sendgrid.net`. |
| **Resend** | `TXT` | `resend._domainkey` | Copy the `p=...` public key `TXT` record shown in the Resend Domains dashboard. |
| **Mailgun** | `TXT` | `k1._domainkey` (or `smtp._domainkey`) | Publish the RSA public key (`k=rsa; p=...`) shown under *Sending → Domain Settings → DNS Records*. |
| **Postmark** | `TXT` | `<timestamp>._domainkey` | Copy the generated hostname and `k=rsa; p=...` `TXT` value from *Sender Signatures → DNS Settings*. |
| **Self-Hosted (Postfix + OpenDKIM)** | `TXT` | `default._domainkey` | Generate a 2048-bit key with `opendkim-genkey -b 2048 -s default -d mail.yourcampus.edu` and publish the generated `default.txt` contents. |

### Generic OpenDKIM Example Record

```text
Host:  default._domainkey.mail.yourcampus.edu
Type:  TXT
Value: v=DKIM1; h=sha256; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA...
```

> **DNS Provider Tip (255-character TXT limit):** A 2048-bit DKIM `TXT` record exceeds 255 bytes. Most DNS UIs (Cloudflare, Route 53, Namecheap) accept the full string automatically or require splitting into adjacent quoted chunks (`"v=DKIM1; k=rsa; p=MII..." "DAQAB"`). Never insert unintended spaces inside the base64 `p=` key.

---

## 4. DMARC (Domain-based Message Authentication, Reporting & Conformance)

**What it does:** DMARC tells receiving mail servers what to do when SPF and DKIM both fail or fail **alignment** (meaning neither the RFC5321 `Return-Path` domain nor the DKIM `d=` signing domain matches the visible `From:` domain in `NOTIFICATION_SENDER_EMAIL`).

### Recommended Staged Rollout

Publish one `TXT` record at **`_dmarc.<your-root-domain>`** (or `_dmarc.mail.yourcampus.edu` if only authenticating the subdomain):

1. **Stage 1 — Monitor (`p=none`, Week 1–2):** Collect reports without rejecting any mail.
   ```text
   Host:  _dmarc.yourcampus.edu
   Type:  TXT
   Value: v=DMARC1; p=none; rua=mailto:dmarc-reports@yourcampus.edu; fo=1
   ```
2. **Stage 2 — Quarantine (`p=quarantine`, Week 3–4):** Route unauthenticated/spoofed mail to spam while verifying reports stay clean.
   ```text
   Host:  _dmarc.yourcampus.edu
   Type:  TXT
   Value: v=DMARC1; p=quarantine; pct=25; rua=mailto:dmarc-reports@yourcampus.edu; adkim=r; aspf=r
   ```
   Raise `pct=100` once aggregate reports show legitimate notification traffic passing both SPF and DKIM.
3. **Stage 3 — Reject (`p=reject`, Production):** Instruct receivers to block spoofed messages posing as your campus domain.
   ```text
   Host:  _dmarc.yourcampus.edu
   Type:  TXT
   Value: v=DMARC1; p=reject; sp=reject; rua=mailto:dmarc-reports@yourcampus.edu; adkim=s; aspf=r
   ```

| Tag | Meaning | Recommended Value |
| --- | --- | --- |
| `v=DMARC1` | Protocol version (must come first) | `DMARC1` |
| `p=` | Policy for root/sender domain (`none`, `quarantine`, `reject`) | Start `none`, advance to `quarantine` then `reject` |
| `sp=` | Policy for subdomains (`none`, `quarantine`, `reject`) | Matches `p=` |
| `pct=` | Percentage of failing messages subject to policy (`0`–`100`) | `25` → `100` during rollout |
| `adkim=` / `aspf=` | Alignment mode: `r` (relaxed, allows subdomains) vs `s` (strict, exact match) | `r` initially; `s` optional later |
| `rua=` | URI(s) for daily XML aggregate delivery reports | `mailto:dmarc-reports@yourcampus.edu` |

---

## 5. Free Verification Checklist

Verify every step before enabling reminder digests in production (`EMAIL_DELIVERY_DISABLED=false`):

- [ ] **1. Inspect live DNS records locally (`dig` / `nslookup`)**
  ```bash
  # Check SPF TXT record
  dig +short TXT mail.yourcampus.edu

  # Check DKIM public key (replace "selector" with google, s1, resend, default, etc.)
  dig +short TXT selector._domainkey.mail.yourcampus.edu

  # Check DMARC policy record
  dig +short TXT _dmarc.yourcampus.edu
  ```
  *Windows alternative:* `nslookup -type=TXT _dmarc.yourcampus.edu`
- [ ] **2. Verify syntax and lookup count with MXToolbox (Free)**
  - Run [MXToolbox SPF Record Lookup](https://mxtoolbox.com/spf.aspx), [DKIM Lookup](https://mxtoolbox.com/dkim.aspx), and [DMARC Lookup](https://mxtoolbox.com/dmarc.aspx) to verify zero syntax errors and **<= 10 SPF DNS lookups**.
- [ ] **3. Check end-to-end alignment with LearnDMARC or Mail-Tester (Free)**
  - Send a test verification or reminder email to the temporary address provided by [LearnDMARC](https://www.learndmarc.com/) or [Mail-Tester](https://www.mail-tester.com/) to inspect live SMTP handshake, SPF alignment, DKIM signature verification, DMARC evaluation, and spam score.
- [ ] **4. Inspect real Gmail `Authentication-Results` header**
  - Send a test password reset or notification email to a test Gmail inbox → Open menu (`⋮`) → **Show original** → Confirm:
    - `SPF: PASS with IP ...`
    - `DKIM: 'PASS' with domain ...`
    - `DMARC: 'PASS'`
- [ ] **5. Monitor ongoing domain reputation (Free)**
  - Register your sending domain on [Google Postmaster Tools](https://postmaster.google.com/) and check [Google Admin Toolbox CheckMX](https://toolbox.googleapps.com/apps/checkmx/) if delivering high volumes to student Gmail accounts.

---

## 6. Troubleshooting Common Deliverability Failures

| Failure / Symptom | Likely Cause | Fix |
| --- | --- | --- |
| **App logs show `[SIMULATED EMAIL DISPATCH]` and nothing arrives** | `EMAIL_DELIVERY_DISABLED=true` or `SMTP_SERVER` is `localhost`/`127.0.0.1`/empty. | Set `EMAIL_DELIVERY_DISABLED=false` and configure valid `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USER`, and `SMTP_PASSWORD` (see [Production Incident Runbook](RUNBOOK.md#scenario-c-email-delivery-failures)). |
| **SPF `PermError: Too many DNS lookups`** | Chained `include:` statements exceed RFC 7208 limit of 10 lookups. | Remove unused `include:` entries, send notifications from one dedicated provider subdomain (`mail.yourcampus.edu`), or replace stale hosts with explicit `ip4:` CIDRs. |
| **SPF `PermError: Multiple SPF records`** | Two separate `TXT` records begin with `v=spf1` on the same hostname. | Merge all mechanisms into a **single** `v=spf1 ... ~all` TXT record and delete the duplicate record. |
| **DKIM `fail` or `temperror (no key for signature)`** | Selector CNAME/TXT missing, wrong domain, or corrupted spaces inside a split 2048-bit `p=` key. | Re-copy the exact selector name (`selector._domainkey`), verify DNS propagation with `dig +short TXT`, and join TXT chunks cleanly with no spaces inside the base64 key. |
| **SPF and DKIM both pass individually, but DMARC fails** | Alignment mismatch: `NOTIFICATION_SENDER_EMAIL` uses `@yourcampus.edu`, while envelope `Return-Path` or DKIM `d=` signs as `@provider-shared.net`. | Enable **Custom Domain Authentication / Custom Return-Path** in your SMTP provider so both DKIM `d=` and `Return-Path` match (or are a subdomain of) the domain in `NOTIFICATION_SENDER_EMAIL` with `adkim=r` / `aspf=r`. |
| **Self-hosted VPS SMTP rejected (`550 5.7.1 Client host rejected` / `PTR missing`)** | Missing Reverse DNS (`PTR`) record or port 25 blocked / poor shared VPS IP reputation. | Ask your VPS provider to configure `PTR` matching your HELO/EHLO hostname, or relay outgoing mail over authenticated TLS (`SMTP_PORT=587`) through an established SMTP provider (SES, Postmark, Resend, Google Workspace). |
| **Emails reach Inbox at first, then slip into Spam later** | High bounce rate from mistyped student addresses or sudden cold volume spikes. | Enable strict domain/format validation and verification links, keep `NOTIFICATION_SENDER_EMAIL` consistent, monitor aggregate `rua` DMARC reports, and warm up new subdomains gradually. |

---

## Related Documentation

- [Production Incident Runbook — Scenario C: Email Delivery Failures](RUNBOOK.md#scenario-c-email-delivery-failures)
- [Deployment & Vercel Configuration Guide](DEPLOYMENT_GUIDE.md)
- [Environment Template (`.env.example`)](../.env.example)
