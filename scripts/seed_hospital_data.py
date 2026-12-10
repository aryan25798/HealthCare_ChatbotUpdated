"""Idempotent production seed script for 100 Specialists (SQL) + 100 General Physicians (Excel).

Strictly adheres to the mandated schemas:
- SQL (specialists.db):
    - Specialist_Doctor_Mapping(id, speciality_name, doctor_name)
    - Specialist_Guidance(id, speciality_name, description)
- Excel (general_physicians.xlsx):
    - Sheet: General_Issue_Doctor_Mapping(issue_name, doctor_name)
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import tempfile
from pathlib import Path

from openpyxl import Workbook, load_workbook

SPECIALIST_DOCTORS: dict[str, list[str]] = {
    "Cardiology": [
        "Dr. Aarav Deshmukh, MD, DM (Cardiology)",
        "Dr. Priya Nair, MD, DM (Cardiology)",
        "Dr. Vikramaditya Kulkarni, MD, FACC",
        "Dr. Elena Rostova, MD, FESC",
        "Dr. Rajeshwar Iyer, MD, DM (Cardiology)",
        "Dr. Meenakshi Subramanian, MD, DNB (Cardiology)",
        "Dr. Marcus Vance, MD, FACC",
        "Dr. Siddharth Malhotra, MD, DM (Cardiology)",
        "Dr. Ananya Chatterjee, MD, DM (Cardiology)",
        "Dr. Tariq Al-Mansoor, MD, FRCP",
        "Dr. Kavita Raghavan, MD, DM (Cardiology)",
        "Dr. Arjun Sengupta, MD, DM (Cardiology)",
        "Dr. Hannah Lindqvist, MD, PhD",
        "Dr. Devendra Joshi, MD, DNB (Cardiology)",
        "Dr. Neha Kapoor, MD, DM (Cardiology)",
        "Dr. Samuel Okafor, MD, FACC",
        "Dr. Pranav Gokhale, MD, DM (Cardiology)",
        "Dr. Shreya Banerjee, MD, DM (Cardiology)",
        "Dr. Kenji Takahashi, MD, FACC",
        "Dr. Rohitashva Verma, MD, DM (Cardiology)",
        "Dr. Farah Siddiqui, MD, DNB (Cardiology)",
        "Dr. Nikhil Chawla, MD, DM (Cardiology)",
        "Dr. Sofia Morales, MD, FACC",
        "Dr. Karthikeya Menon, MD, DM (Cardiology)",
        "Dr. Nandini Bhatia, MD, DM (Cardiology)",
    ],
    "Neurology": [
        "Dr. Ishaan Mukherjee, MD, DM (Neurology)",
        "Dr. Deepika Krishnamurthy, MD, DM (Neurology)",
        "Dr. Alexander Sterling, MD, FAAN",
        "Dr. Raghavendra Rao, MD, DM (Neurology)",
        "Dr. Sunita Deshpande, MD, DNB (Neurology)",
        "Dr. Mei-Ling Zhou, MD, PhD",
        "Dr. Aditya Narayanan, MD, DM (Neurology)",
        "Dr. Pallavi Kulkarni, MD, DM (Neurology)",
        "Dr. Henrik Sorensen, MD, PhD",
        "Dr. Vivek Trivedi, MD, DM (Neurology)",
        "Dr. Ayesha Qureshi, MD, DNB (Neurology)",
        "Dr. Gaurav Patnaik, MD, DM (Neurology)",
        "Dr. Claire Beaumont, MD, FRCP",
        "Dr. Harishankar Pillai, MD, DM (Neurology)",
        "Dr. Swati Saxena, MD, DM (Neurology)",
        "Dr. Daniel Kim, MD, FAAN",
        "Dr. Manishankar Tiwari, MD, DM (Neurology)",
        "Dr. Rekha Sundaram, MD, DNB (Neurology)",
        "Dr. Matteo Conti, MD, PhD",
        "Dr. Pranoti Sawant, MD, DM (Neurology)",
        "Dr. Sameer Bedi, MD, DM (Neurology)",
        "Dr. Amrita Ghosh, MD, DM (Neurology)",
        "Dr. Yusuf Abdullahi, MD, MRCP",
        "Dr. Tarun Agarwal, MD, DM (Neurology)",
        "Dr. Lakshmi Venkatesh, MD, DM (Neurology)",
    ],
    "Orthopedics": [
        "Dr. Suryaprakash Reddy, MS (Ortho), DNB",
        "Dr. Madhuri Gokhale, MS (Ortho), FRCS",
        "Dr. Jonathan Mercer, MD, FAAOS",
        "Dr. Abhishek Rajput, MS (Ortho), MCh",
        "Dr. Snehalata Kamat, MS (Ortho)",
        "Dr. Lukas Weber, MD, PhD",
        "Dr. Varun Choudhary, MS (Ortho), DNB",
        "Dr. Shalini Nambiar, MS (Ortho)",
        "Dr. David Osei, MD, FRCS (Orth)",
        "Dr. Kunal Bharadwaj, MS (Ortho), MCh",
        "Dr. Ritika Malhotra, MS (Ortho)",
        "Dr. Santosh Hegde, MS (Ortho), DNB",
        "Dr. Isabel Fernandez, MD, PhD",
        "Dr. Harpreet Gill, MS (Ortho)",
        "Dr. Divya Mahajan, MS (Ortho), DNB",
        "Dr. Thomas Gallagher, MD, FAAOS",
        "Dr. Nitin Gadkari-Patil, MS (Ortho)",
        "Dr. Poornima Shetty, MS (Ortho)",
        "Dr. Hiroshi Sato, MD, PhD",
        "Dr. Ashwin Deshmukh, MS (Ortho), MCh",
        "Dr. Bhavna Rathore, MS (Ortho)",
        "Dr. Rakesh Solanki, MS (Ortho), DNB",
        "Dr. Nadia Mansour, MD, FRCS",
        "Dr. Chetan Kothari, MS (Ortho)",
        "Dr. Gayatri Shenoy, MS (Ortho), DNB",
    ],
    "Gastroenterology": [
        "Dr. Saurabh Sengupta, MD, DM (Gastro)",
        "Dr. Vandana Ramakrishnan, MD, DM (Gastro)",
        "Dr. Benjamin Alvarez, MD, FACG",
        "Dr. Pankaj Kaushik, MD, DM (Gastro)",
        "Dr. Aparna Krishnan, MD, DNB (Gastro)",
        "Dr. Grace Adeyemi, MD, MRCP",
        "Dr. Mohit Bhatnagar, MD, DM (Gastro)",
        "Dr. Radhika Menon, MD, DM (Gastro)",
        "Dr. Stefan Novak, MD, PhD",
        "Dr. Naveen Chhabra, MD, DM (Gastro)",
        "Dr. Zoya Mirza, MD, DNB (Gastro)",
        "Dr. Krishnanunni Nair, MD, DM (Gastro)",
        "Dr. Emily Carter, MD, AGAF",
        "Dr. Rajeshwari Parikh, MD, DM (Gastro)",
        "Dr. Vinayak Joshi, MD, DM (Gastro)",
        "Dr. Omar Farooq, MD, FACG",
        "Dr. Shilpa Kulkarni, MD, DNB (Gastro)",
        "Dr. Deepak Talwar, MD, DM (Gastro)",
        "Dr. Ji-Hoon Park, MD, PhD",
        "Dr. Anirudh Bhattacharya, MD, DM (Gastro)",
        "Dr. Meera Natarajan, MD, DM (Gastro)",
        "Dr. Harshvardhan Singh, MD, DNB (Gastro)",
        "Dr. Laura Rossi, MD, PhD",
        "Dr. Suhasini Rao, MD, DM (Gastro)",
        "Dr. Alok Vashisht, MD, DM (Gastro)",
    ],
}

SPECIALIST_GUIDANCE: dict[str, str] = {
    "Cardiology": (
        "1. Gather recent blood pressure, resting heart rate, and blood lipid/glucose readings along with any prior ECG or echocardiogram reports.\n"
        "2. List all current heart, blood-pressure, or blood-thinning medications and exact dosages to share with the cardiologist.\n"
        "3. Avoid heavy meals, caffeine, or strenuous exercise for at least 2 hours before your cardiology visit.\n"
        "4. Note when symptoms occur (at rest vs. exertion), their duration, and any triggers; seek emergency care immediately if chest pain worsens."
    ),
    "Neurology": (
        "1. Keep a brief symptom diary noting frequency, duration, triggers, and time of day of headaches, dizziness, or sensory changes.\n"
        "2. Bring prior brain or spine imaging (MRI/CT scans on CD or portal), EEG/EMG reports, and any current neurological prescriptions.\n"
        "3. Ask a family member or caregiver to accompany you if you experience memory lapses, balance difficulty, or fainting episodes.\n"
        "4. Avoid alcohol or sedating over-the-counter antihistamines before your evaluation unless prescribed by your physician."
    ),
    "Orthopedics": (
        "1. Bring recent X-rays, MRI reports, or bone-density scans for the affected joint, limb, or spine region.\n"
        "2. Wear loose, comfortable clothing that allows easy examination of the painful joint or back.\n"
        "3. Note the exact injury date, movements that aggravate or relieve pain, and any prior physiotherapy or brace usage.\n"
        "4. Avoid high-impact activity or heavy lifting prior to your consultation to prevent aggravating acute inflammation."
    ),
    "Gastroenterology": (
        "1. Fast for 6–8 hours prior to morning appointments if advised for baseline blood work or abdominal ultrasound; plain water is permitted unless instructed otherwise.\n"
        "2. Bring previous endoscopy, colonoscopy, liver function, or stool test reports along with a list of NSAIDs, antacids, or supplements.\n"
        "3. Track dietary triggers, meal timing, bowel pattern changes, and any unintentional weight change over the past 4 weeks.\n"
        "4. Stay hydrated with small sips of water and avoid spicy, acidic, or high-fat meals on the day of your consultation."
    ),
}

GENERAL_PHYSICIANS: dict[str, list[str]] = {
    "Fever": [
        "Dr. Anjali Sharma, MBBS, MD (General Medicine)",
        "Dr. Rohan Kulkarni, MBBS, DNB (Family Medicine)",
        "Dr. Catherine Brooks, MD (Internal Medicine)",
        "Dr. Farhan Siddiqui, MBBS, MD",
        "Dr. Sneha Varghese, MBBS, MD (General Medicine)",
        "Dr. Pradeep Chaturvedi, MBBS, DNB",
        "Dr. Olivia Bennett, MD (Family Medicine)",
        "Dr. Karthik Subramanian, MBBS, MD",
        "Dr. Nidhi Bansal, MBBS, MD (General Medicine)",
        "Dr. Samuel Mensah, MD (Internal Medicine)",
    ],
    "Headache": [
        "Dr. Pooja Deshpande, MBBS, MD (General Medicine)",
        "Dr. Vivek Khurana, MBBS, DNB (Family Medicine)",
        "Dr. Rachel Greenwald, MD (Internal Medicine)",
        "Dr. Sameer Kulkarni, MBBS, MD",
        "Dr. Tanvi Gokhale, MBBS, MD (General Medicine)",
        "Dr. Imran Qadri, MBBS, DNB",
        "Dr. Daniel Morales, MD (Family Medicine)",
        "Dr. Archana Iyer, MBBS, MD",
        "Dr. Gaurav Mehra, MBBS, MD (General Medicine)",
        "Dr. Chloe Dubois, MD (General Practice)",
    ],
    "Common Cold": [
        "Dr. Revathi Menon, MBBS, MD (General Medicine)",
        "Dr. Akashdeep Singh, MBBS, DNB (Family Medicine)",
        "Dr. Hannah Kim, MD (Family Medicine)",
        "Dr. Nitish Verma, MBBS, MD",
        "Dr. Shruti Patwardhan, MBBS, MD (General Medicine)",
        "Dr. Zafar Hussain, MBBS, DNB",
        "Dr. Liam O'Connor, MD (General Practice)",
        "Dr. Bhavika Shah, MBBS, MD",
        "Dr. Manoj Tiwari, MBBS, MD (General Medicine)",
        "Dr. Naomi Tanaka, MD (Internal Medicine)",
    ],
    "Cough": [
        "Dr. Sunanda Roy, MBBS, MD (General Medicine)",
        "Dr. Yashwant Pawar, MBBS, DNB (Family Medicine)",
        "Dr. Ethan Brooks, MD (Internal Medicine)",
        "Dr. Kavya Krishnan, MBBS, MD",
        "Dr. Ritesh Malhotra, MBBS, MD (General Medicine)",
        "Dr. Saira Khan, MBBS, DNB",
        "Dr. Lucas Martin, MD (Family Medicine)",
        "Dr. Pallav Choudhary, MBBS, MD",
        "Dr. Deepthi Nair, MBBS, MD (General Medicine)",
        "Dr. Kwame Boateng, MD (Internal Medicine)",
    ],
    "Sore Throat": [
        "Dr. Meghna Kapoor, MBBS, MD (General Medicine)",
        "Dr. Amitabh Sengupta, MBBS, DNB (Family Medicine)",
        "Dr. Sophie Laurent, MD (General Practice)",
        "Dr. Saurav Jindal, MBBS, MD",
        "Dr. Vasudha Rao, MBBS, MD (General Medicine)",
        "Dr. Bilal Ansari, MBBS, DNB",
        "Dr. Nathan Price, MD (Family Medicine)",
        "Dr. Anupama Hegde, MBBS, MD",
        "Dr. Vikram Sethi, MBBS, MD (General Medicine)",
        "Dr. Marta Kowalska, MD (Internal Medicine)",
    ],
    "Body Ache": [
        "Dr. Seema Bhatia, MBBS, MD (General Medicine)",
        "Dr. Raghuveer Chauhan, MBBS, DNB (Family Medicine)",
        "Dr. Joshua Reed, MD (Internal Medicine)",
        "Dr. Nandita Das, MBBS, MD",
        "Dr. Prashant Dubey, MBBS, MD (General Medicine)",
        "Dr. Amina Yusuf, MBBS, DNB",
        "Dr. Clara Jensen, MD (Family Medicine)",
        "Dr. Harsha Vardhan, MBBS, MD",
        "Dr. Priyanka Saxena, MBBS, MD (General Medicine)",
        "Dr. Victor Alvarez, MD (General Practice)",
    ],
    "Seasonal Flu": [
        "Dr. Madhavi Joshi, MBBS, MD (General Medicine)",
        "Dr. Tarunendra Gupta, MBBS, DNB (Family Medicine)",
        "Dr. Rebecca Foster, MD (Internal Medicine)",
        "Dr. Naveed Akhtar, MBBS, MD",
        "Dr. Ashlesha Kulkarni, MBBS, MD (General Medicine)",
        "Dr. Deepak Mishra, MBBS, DNB",
        "Dr. Owen Hughes, MD (Family Medicine)",
        "Dr. Kritika Nair, MBBS, MD",
        "Dr. Rajeev Lochan, MBBS, MD (General Medicine)",
        "Dr. Min-Jae Lee, MD (Internal Medicine)",
    ],
    "Mild Gastritis / Acidity": [
        "Dr. Smita Agarwal, MBBS, MD (General Medicine)",
        "Dr. Vishal Deshmukh, MBBS, DNB (Family Medicine)",
        "Dr. Nora Lindholm, MD (Internal Medicine)",
        "Dr. Adnan Shaikh, MBBS, MD",
        "Dr. Rohini Sundaram, MBBS, MD (General Medicine)",
        "Dr. Yogeshwari Patel, MBBS, DNB",
        "Dr. Gabriel Costa, MD (Family Medicine)",
        "Dr. Anirban Dutta, MBBS, MD",
        "Dr. Kanika Sharma, MBBS, MD (General Medicine)",
        "Dr. Ibrahim Diallo, MD (Internal Medicine)",
    ],
    "Fatigue": [
        "Dr. Jaya Menon, MBBS, MD (General Medicine)",
        "Dr. Siddhant Bhosale, MBBS, DNB (Family Medicine)",
        "Dr. Laura Mitchell, MD (Internal Medicine)",
        "Dr. Faisal Rahman, MBBS, MD",
        "Dr. Rashmi Tripathi, MBBS, MD (General Medicine)",
        "Dr. Omkar Kulkarni, MBBS, DNB",
        "Dr. Tobias Richter, MD (Family Medicine)",
        "Dr. Divyani Shetty, MBBS, MD",
        "Dr. Nikhilesh Rao, MBBS, MD (General Medicine)",
        "Dr. Mei Chen, MD (Internal Medicine)",
    ],
    "Allergic Rhinitis": [
        "Dr. Chitra Balasubramanian, MBBS, MD (General Medicine)",
        "Dr. Mayank Rastogi, MBBS, DNB (Family Medicine)",
        "Dr. Sarah Jenkins, MD (Family Medicine)",
        "Dr. Wasim Akram, MBBS, MD",
        "Dr. Ipsita Chatterjee, MBBS, MD (General Medicine)",
        "Dr. Kirtan Patel, MBBS, DNB",
        "Dr. Mateo Silva, MD (General Practice)",
        "Dr. Veena Ramaswamy, MBBS, MD",
        "Dr. Harshil Dave, MBBS, MD (General Medicine)",
        "Dr. Elena Petrova, MD (Internal Medicine)",
    ],
}


def ensure_specialists_schema(conn: sqlite3.Connection) -> None:
    """Create strict specialist SQL tables and indexes if absent."""
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Specialist_Doctor_Mapping (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            speciality_name TEXT NOT NULL,
            doctor_name TEXT NOT NULL,
            UNIQUE(speciality_name, doctor_name)
        );
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_specialist_speciality
        ON Specialist_Doctor_Mapping(speciality_name);
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Specialist_Guidance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            speciality_name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL
        );
        """
    )
    conn.commit()


def seed_specialists_db(db_path: Path, force: bool = False) -> dict[str, int]:
    """Idempotently seed 100 specialist doctors and 4 guidance entries into SQLite."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    try:
        ensure_specialists_schema(conn)
        existing_docs = conn.execute(
            "SELECT COUNT(*) FROM Specialist_Doctor_Mapping"
        ).fetchone()[0]
        existing_guidance = conn.execute(
            "SELECT COUNT(*) FROM Specialist_Guidance"
        ).fetchone()[0]

        if force:
            conn.execute("DELETE FROM Specialist_Doctor_Mapping")
            conn.execute("DELETE FROM Specialist_Guidance")
            conn.commit()
            existing_docs = 0
            existing_guidance = 0

        seeded_docs = 0
        if existing_docs == 0:
            rows = [
                (speciality, doctor)
                for speciality, doctors in SPECIALIST_DOCTORS.items()
                for doctor in doctors
            ]
            conn.executemany(
                "INSERT OR IGNORE INTO Specialist_Doctor_Mapping (speciality_name, doctor_name) VALUES (?, ?)",
                rows,
            )
            seeded_docs = len(rows)

        seeded_guidance = 0
        if existing_guidance == 0:
            g_rows = list(SPECIALIST_GUIDANCE.items())
            conn.executemany(
                "INSERT OR IGNORE INTO Specialist_Guidance (speciality_name, description) VALUES (?, ?)",
                g_rows,
            )
            seeded_guidance = len(g_rows)

        conn.commit()
        total_docs = conn.execute(
            "SELECT COUNT(*) FROM Specialist_Doctor_Mapping"
        ).fetchone()[0]
        total_guidance = conn.execute(
            "SELECT COUNT(*) FROM Specialist_Guidance"
        ).fetchone()[0]
        return {
            "specialists_seeded": seeded_docs,
            "specialists_total": total_docs,
            "guidance_seeded": seeded_guidance,
            "guidance_total": total_guidance,
        }
    finally:
        conn.close()


def _write_excel_atomic(excel_path: Path, rows: list[tuple[str, str]]) -> None:
    excel_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "General_Issue_Doctor_Mapping"
    ws.append(["issue_name", "doctor_name"])
    for issue_name, doctor_name in rows:
        ws.append([issue_name, doctor_name])

    fd, tmp_name = tempfile.mkstemp(
        prefix=".tmp_gp_", suffix=".xlsx", dir=str(excel_path.parent)
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        wb.save(tmp_path)
        wb.close()
        os.replace(tmp_path, excel_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _count_excel_rows(excel_path: Path) -> int:
    wb = load_workbook(excel_path, read_only=True, data_only=True)
    try:
        if "General_Issue_Doctor_Mapping" not in wb.sheetnames:
            return 0
        ws = wb["General_Issue_Doctor_Mapping"]
        count = 0
        for idx, row in enumerate(ws.iter_rows(values_only=True)):
            if idx == 0:
                continue
            if row and row[0] and row[1]:
                count += 1
        return count
    finally:
        wb.close()


def seed_general_excel(excel_path: Path, force: bool = False) -> dict[str, int]:
    """Idempotently seed 100 general physicians into general_physicians.xlsx."""
    needs_seed = force or not excel_path.exists()
    existing_count = 0
    if not needs_seed:
        existing_count = _count_excel_rows(excel_path)
        if existing_count == 0:
            needs_seed = True

    if needs_seed:
        rows = [
            (issue_name, doctor_name)
            for issue_name, doctors in GENERAL_PHYSICIANS.items()
            for doctor_name in doctors
        ]
        _write_excel_atomic(excel_path, rows)
        return {
            "general_seeded": len(rows),
            "general_total": len(rows),
        }

    return {
        "general_seeded": 0,
        "general_total": existing_count,
    }


def seed_all(data_dir: Path | str | None = None, force: bool = False) -> dict[str, int]:
    """Run both specialist SQL and general Excel seeders idempotently."""
    if data_dir is None:
        raw = os.getenv("DATA_DIR", "./data").strip() or "./data"
        resolved = Path(raw)
        if not resolved.is_absolute():
            resolved = (Path(__file__).resolve().parent.parent / resolved).resolve()
    else:
        resolved = Path(data_dir).resolve()

    resolved.mkdir(parents=True, exist_ok=True)
    sql_stats = seed_specialists_db(resolved / "specialists.db", force=force)
    excel_stats = seed_general_excel(
        resolved / "general_physicians.xlsx", force=force
    )
    return {**sql_stats, **excel_stats}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotently seed 100 Specialists (SQL) and 100 General Physicians (Excel)."
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Target data directory (defaults to DATA_DIR env var or ./data)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Clear and re-seed specialist and general physician datasets.",
    )
    args = parser.parse_args()
    summary = seed_all(data_dir=args.data_dir, force=args.force)
    print(f"Hospital seed complete: {summary}")


if __name__ == "__main__":
    main()
