# 💰 FinTrack – Personal Expense Tracker

### Track Smarter. Spend Better. Save More.

**FinTrack** is a full-stack personal finance management web application built using Python and Flask. It helps users track their income and expenses, manage monthly budgets, monitor spending habits, and gain meaningful insights into their financial activities through an intuitive dashboard.

🌐 **Live Demo:** https://fintrack-zzq2.onrender.com/

---

## ✨ Features

### 🔐 User Authentication
- User registration and login.
- Secure password hashing.
- Session-based authentication.
- Protected user dashboards.

### 📊 Financial Dashboard
- Overview of total income and expenses.
- Remaining balance tracking.
- Monthly financial summaries.
- Interactive charts and visualizations.

### 💳 Transaction Management
- Add, edit, and delete transactions.
- Track both income and expenses.
- Categorize transactions.
- Record payment methods and transaction dates.
- View transaction history.

### 🎯 Budget Management
- Set monthly spending budgets.
- Monitor category-wise expenses.
- Track budget utilization.
- Visualize spending against budget limits.

### 📈 Financial Analytics
- Visualize spending patterns.
- Analyze category-wise expenses.
- Compare income and expenses.
- Understand monthly financial trends.

---

## 🛠️ Tech Stack

| Category | Technologies |
|---|---|
| Backend | Python, Flask |
| Database | SQLite / SQLAlchemy |
| Frontend | HTML5, CSS3, JavaScript |
| UI Framework | Bootstrap 5 |
| Data Visualization | Chart.js |
| ORM | Flask-SQLAlchemy |
| Deployment | Render |
| Version Control | Git & GitHub |

---

## 📸 Application Preview

Explore the live application:

👉 https://fintrack-zzq2.onrender.com/

*Screenshots of the dashboard, transactions, and analytics can be added here.*

---

## ⚙️ Installation & Setup

Follow these steps to run FinTrack locally.

**1. Clone the repository**

```bash
git clone https://github.com/YOUR_USERNAME/FinTrack.git
```

**2. Navigate to the project directory**

```bash
cd FinTrack
```

**3. Create a virtual environment**

```bash
python -m venv venv
```

Activate it:

Windows:
```bash
venv\Scripts\activate
```

macOS / Linux:
```bash
source venv/bin/activate
```

**4. Install dependencies**

```bash
pip install -r requirements.txt
```

**5. Configure environment variables**

Create a `.env` file in the root directory:

```env
SECRET_KEY=your_secret_key
DATABASE_URL=your_database_url
```

Use the environment variable names supported by your application's configuration.

**6. Run the application**

```bash
python app.py
```

Open your browser and visit:

```text
http://127.0.0.1:5000/
```

---

## 📁 Project Structure

```text
FinTrack/
│
├── app.py
├── config.py
├── requirements.txt
├── Procfile
├── render.yaml
├── .env
├── .gitignore
│
├── models/
│
├── routes/
│
├── services/
│
├── templates/
│
├── static/
│   ├── css/
│   └── js/
│
└── tests/
```

---

## 🚀 Deployment

FinTrack is hosted on **Render**.

Deployment workflow:

1. Push the project to GitHub.
2. Connect the GitHub repository to Render.
3. Configure the build and start commands.
4. Add the required environment variables.
5. Deploy the application.

**Live Application:** https://fintrack-zzq2.onrender.com/

---

## 🔒 Security

- Password hashing.
- Environment-based configuration.
- Server-side input validation.
- User-specific data access.
- Protected application routes.

---

## 🎯 Project Objective

The objective of FinTrack is to simplify personal financial management by combining transaction tracking, budget monitoring, and financial analytics into one accessible platform.

This project demonstrates practical implementation of Python web development, database integration, authentication, frontend development, and application deployment.

---
⭐ If you find this project interesting, consider giving the repository a star!
