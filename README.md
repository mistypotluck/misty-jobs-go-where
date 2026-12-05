# 💼 MistyJobsGoWhere

🌐 **Live Cloud Run App:** [https://misty-jobs-go-where-879685998848.asia-southeast1.run.app](https://misty-jobs-go-where-879685998848.asia-southeast1.run.app)

> **Built from scratch at the Google · Google DeepMind · 65 Labs Hackathon** using **Gemini 4**, the **Google Gemini API**, and **Google Cloud Run**.

**MistyJobsGoWhere** is an AI-assisted daily job monitor and application CRM built for **mid-career switchers in Singapore** targeting specific roles across public sector agencies (**Careers@Gov**) and selected recruitment agencies on **MyCareersFuture** (verified by ACRA UEN).

---

## ✨ Core Workflow & Where Gemini Helps

1. **Unified Dual-Portal Live Ingestion**:
   - **Careers@Gov (`jobs.careers.gov.sg`)**: Parses Next.js React Server Component (RSC) flight streams across HRP, Workable, and Greenhouse ATS feeds (~2,165+ live roles) and filters by target ministries/statutory boards.
   - **MyCareersFuture (`api.mycareersfuture.gov.sg`)**: Resolves selected recruitment agencies by ACRA **UEN** (e.g., ScienTec Consulting `200409964K`), fetches active postings, and applies custom include/exclude role rules and salary floors.
2. **✨ Gemini Mid-Career Fit & Pitch Coach (`GEMINI_API_KEY`)**:
   - On any matched job card, clicking **✨ Gemini Fit** sends the live role title, agency/ministry, hiring client, and job snippet to **Google Gemini (`gemini-2.5-flash`)** to generate:
     - **Why It Fits a Mid-Career Switcher**
     - **Transferable Skills to Highlight on Your CV**
     - **Smart Question to Ask the Recruiter / Hiring Manager**
3. **Privacy-Safe Dual Mode (Visitor Showcase vs. Owner CRM)**:
   - **Portfolio Visitor Mode (Default on public URL)**: Judges and recruiters can explore live Singapore job matches, test **✨ Gemini Fit** on real listings, and preview a read-only showcase Kanban board — while private job applications and Telegram bot tokens stay completely hidden.
   - **Owner Mode (HMAC-Signed Passcode Session)**: Unlocks the real private Kanban & Table Application Tracker (tracking agency consultant contacts, end hiring clients, CV versions, follow-up dates, and interview logs), rule editing, and **Telegram Bot** daily push digests.

---

## 🛠 Architecture & Google Services Used

- **Development Harness**: Built from scratch with **Gemini 4** in Google Antigravity.
- **Runtime AI**: **Google Gemini API** (`generativelanguage.googleapis.com`, `gemini-2.5-flash`) for live mid-career role-fit analysis with in-memory caching.
- **Cloud Hosting**: Containerized zero-dependency Python 3.13 server (`Dockerfile`) deployed on **Google Cloud Run** (`asia-southeast1` Singapore), auto-seeding live portal matches on cold start.

---

## 🚀 Run Locally

```bash
# Optional environment variables
export GEMINI_API_KEY="your-gemini-api-key"
export OWNER_PASSCODE="your-secret-passcode"

python app.py --port 8765 --open-browser
```

## ☁️ Deploy to Google Cloud Run

Deploy directly from GitHub on **Google Cloud Run** (Dockerfile build, Port `8080`, Region `asia-southeast1`) with environment variables:
- `GEMINI_API_KEY` — Google AI Studio API key for live **✨ Gemini Fit** coaching
- `OWNER_PASSCODE` — Secret passcode to unlock Owner Mode
- `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` *(optional)* — For daily Telegram push digests

---

## 📄 License

Released under the [MIT License](./LICENSE).
