# MobiLoop — Assistive Device Lending & Refurbishing Network

MobiLoop connects donors, volunteer refurbishing technicians, and borrowers for **wheelchairs, walkers, crutches, walking sticks, and hearing aids**. It features **passwordless Email OTP authentication**, **QR-based device tracking**, **FIFO waiting lists**, **early direct borrower-to-borrower handover**, and an **advisory ONNX MobileNetV2 AI photo damage checker** (technician decision is always final).

Frontend design system (`DESIGN.md`) and 10 UI screens were designed in **Google Stitch** and translated into mobile-first, accessible **Bootstrap 5** Django templates.

---

## Architecture & ER Diagram Summary

```text
User (email unique, role: DONOR | BORROWER | TECHNICIAN | ADMIN)
 ├── 1:1 BorrowerProfile (private id_document, prescription_document, height_cm, weight_kg, approval_status)
 ├── 1:1 TechnicianProfile (skills, is_active)
 ├── 1:N EmailOTP (email, code_hash, purpose REGISTER/LOGIN, expires_at, attempts, is_used, ip_address)
 └── 1:N Notification (message, type, is_read)

DeviceCategory (name, slug, default_loan_days, max_extensions)
 └── 1:N Device (donor, condition, size, weight_capacity_kg, height_min/max_cm, photo, qr_code, status, times_transferred, needs_attention)
       ├── 1:N DevicePhoto (image [EXIF-stripped], stage DONATION/RETURN/HANDOVER/INSPECTION)
       │     └── 1:1 AIDamageReport (model_version, predicted_label, confidence, is_uncertain, probabilities, status, technician_decision)
       ├── 1:N InspectionLog (technician, checklist JSON, result PASS/FAIL, ai_report FK)
       ├── 1:N Feedback (user, rating, comment) [unique per user+device]
       └── 1:N Loan (borrower, start_date, due_date, status, extension_count) [DB constraint: max 1 active loan per device]
             ├── 1:N ExtensionRequest (reason, extra_days, status, reviewed_by)
             └── 1:N TransferRequest (from_user, to_user, method CENTER/DIRECT, status, otp_code_hash, expires_at, checklists)

WaitingList (borrower, category, specs, position, status WAITING/ASSIGNED/FULFILLED/CANCELLED, assigned_device, expires_at)
LoanRequest (borrower, category, preferred_device, status, reviewed_by)
```

---

## Local Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt

copy .env.example .env          # On Linux/macOS: cp .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

### Demo Accounts (Passwordless Email OTP)
In development, OTP emails print directly to your **console terminal**:
- **Admin:** `admin@mobiloop.demo`
- **Technician:** `tech@mobiloop.demo`
- **Donor:** `donor@mobiloop.demo`
- **Approved Borrower:** `borrower1@mobiloop.demo`
- **Pending Borrower:** `borrower2@mobiloop.demo`

To access Django's `/admin/` password login as superuser:
```bash
python manage.py createsuperuser
```

### Running Tests & Self-Checks
```bash
python manage.py test apps.accounts apps.devices apps.loans apps.transfers apps.ai_inspection
python manage.py send_reminders    # fallback command without Celery
python manage.py ai_selftest       # test ONNX model on 5 sample test images
python manage.py export_ai_feedback --output feedback.csv
```

### Celery & Redis (Optional Locally, Required in Prod)
```bash
celery -A config worker -l info
celery -A config beat -l info
```

---

## Gmail App Password Setup (Production SMTP)
1. Enable **2-Step Verification** on your Google account.
2. Go to **Google Account → Security → App passwords** and create a password for "Mail".
3. Set in `.env` / Railway variables:
   ```env
   EMAIL_HOST=smtp.gmail.com
   EMAIL_PORT=587
   EMAIL_USE_TLS=True
   EMAIL_HOST_USER=your-address@gmail.com
   EMAIL_HOST_PASSWORD=your-16-char-app-password
   DEFAULT_FROM_EMAIL=your-address@gmail.com
   ```

---

## AI Module Training & Retraining
PyTorch is isolated in `ml/requirements-train.txt` so Railway deploys remain small (inference uses **`onnxruntime + numpy + Pillow`** only).

See [ml/README_ML.md](ml/README_ML.md) for full local and Google Colab (free T4 GPU) steps.
Model card and evaluation metrics live in `models_store/model_card.md` and `models_store/metrics.json`.

**Important:** The current model was trained on the MIT-licensed `khoaliamle/Corrosion_Rust` proxy dataset (`no rust` → `GOOD`, `rust` → `DAMAGED`). It is **advisory only** and never alters device status automatically.

---

## Railway Deployment
1. Push the repository (ensure `datasets/` is ignored via `.gitignore`, while `models_store/damage_model.onnx` and `models_store/labels.json` **are** committed).
2. Provision **PostgreSQL** and **Redis** plugins in Railway.
3. Create 3 services from the same repo using `Procfile`:
   - `web`: `gunicorn config.wsgi --log-file -` (release runs `migrate` + `collectstatic`)
   - `worker`: `celery -A config worker -l info`
   - `beat`: `celery -A config beat -l info`
4. Set environment variables from `.env.example` (`DJANGO_SETTINGS_MODULE=config.settings.prod`, `SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `CLOUDINARY_URL`, `EMAIL_*`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`, `OTP_SEND_ASYNC=True`, `AI_RUN_ASYNC=True`).
=======
# Mobiloop
>>>>>>> 70afd2937dfedc47ee972d1df361683e5a5f60b5f81c71228dc760607b2ac988
