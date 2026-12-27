# SpendWise

**Track smarter. Spend better. Save more.**

SpendWise is a full-stack personal monthly expense management web application built with React, Vite, Tailwind CSS, Recharts, Framer Motion, FastAPI, SQLite, and SQLAlchemy.

## Features

- **Dashboard**: Personalized greeting, month/year selector, 4 animated summary cards with sparklines and month-over-month comparisons, Digital Balance Card with privacy toggle, Quick-Add frequent expenses, Budget Alerts, and Smart Financial Insights.
- **Transactions**: Full CRUD with slide-in drawer, 13 expense categories + 5 income categories, 5 payment methods, recurring monthly transactions (deduplicated), search, filters, sorting, pagination, delete confirmation, and Undo Delete.
- **Budget Planner**: Monthly salary, additional income, savings target, fixed expenses benchmark, and category-wise spending limits with live formula calculation.
- **Interactive Analytics**: Doughnut chart, daily/weekly/yearly spending area chart, 6-month income vs. expenses bar chart, savings growth line chart, and color-coded category budget progress bars.
- **Savings Goals**: Goal creation, animated circular progress rings, required monthly contribution calculation, add/withdraw tracking separate from expenses, and milestone celebrations.
- **Reports & Exports**: Monthly PDF reports (with charts & tables), CSV export, annual financial summary, two-month comparison, and print-ready layout.
- **Settings & Persistence**: SQLite storage with integer paise precision, profile & currency customization, dark/light theme, JSON backup & restore, optional demo data loader, and full reset.

## Quick Start

### One-Command Start

```bash
chmod +x start.sh
./start.sh
```

Then open **http://localhost:5173** in your browser.

### Manual Setup

**Backend (FastAPI + SQLite)**

```bash
cd backend
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/uvicorn app.main:app --reload --port 8008
```

**Frontend (React + Vite)**

```bash
cd frontend
npm install
npm run dev
```
