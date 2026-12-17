from semantic_engine import semantic_engine
from gemini_engine import query_gemini
import pandas as pd
import joblib
import re
from pathlib import Path
from difflib import SequenceMatcher

model = joblib.load("academic_chatbot_model.pkl")
df = pd.read_csv("academic_chatbot_dataset.csv")
BASE_DIR = Path(__file__).resolve().parent

last_prediction = {
    "intent": None,
    "confidence": None
}

response_en_map = (
    df.drop_duplicates("intent")
      .set_index("intent")["response_en"]
      .to_dict()
)

response_bm_map = (
    df.drop_duplicates("intent")
      .set_index("intent")["response_bm"]
      .to_dict()
)

source_map = (
    df.drop_duplicates("intent")
      .set_index("intent")["source_url"]
      .to_dict()
)

conversation_context = {
    "last_intent": None,
    "last_document": None,
    "last_document_file": None,
    "last_language": "en",
    "last_suggestions": [],
    "ui_kind": None,
    "ui_choices": [],
}

FOLLOW_UP_OPTIONS = {
    "add_drop_course": [
        {"key": "1", "en": "Add/drop period", "bm": "Tempoh tambah/gugur"},
        {"key": "2", "en": "Course registration rules", "bm": "Peraturan pendaftaran kursus"},
    ],
    "course_registration": [
        {"key": "1", "en": "Course registration process", "bm": "Proses pendaftaran kursus"},
        {"key": "2", "en": "Add/drop course", "bm": "Tambah/gugur kursus"},
        {"key": "3", "en": "Academic calendar", "bm": "Kalendar akademik"},
    ],
    "academic_calendar": [
        {"key": "1", "en": "Semester dates", "bm": "Tarikh semester"},
        {"key": "2", "en": "Examination week", "bm": "Minggu peperiksaan"},
        {"key": "3", "en": "University holidays", "bm": "Cuti universiti"},
    ],
    "final_exam": [
        {"key": "1", "en": "Exam timetable", "bm": "Jadual peperiksaan"},
        {"key": "2", "en": "Examination week", "bm": "Minggu peperiksaan"},
        {"key": "3", "en": "Final examination information", "bm": "Maklumat peperiksaan akhir"},
    ],
    "graduation": [
        {"key": "1", "en": "Graduation eligibility", "bm": "Kelayakan graduasi"},
        {"key": "2", "en": "Convocation information", "bm": "Maklumat konvokesyen"},
    ],
    "fee_payment": [
        {"key": "1", "en": "Tuition fee details", "bm": "Maklumat yuran pengajian"},
        {"key": "2", "en": "Payment methods", "bm": "Kaedah bayaran"},
    ],
    "cgpa_gpa": [
        {"key": "1", "en": "Academic status", "bm": "Status akademik"},
        {"key": "2", "en": "Academic regulation", "bm": "Peraturan akademik"},
    ],
    "academic_regulation": [
        {"key": "1", "en": "GPA / CGPA", "bm": "GPA / CGPA"},
        {"key": "2", "en": "Course registration rules", "bm": "Peraturan pendaftaran kursus"},
    ],
}


def set_ui_choices(kind, choices):
    conversation_context["ui_kind"] = kind
    conversation_context["ui_choices"] = choices or []


def get_ui_payload():
    return {
        "kind": conversation_context.get("ui_kind"),
        "choices": conversation_context.get("ui_choices") or [],
        "language": conversation_context.get("last_language", "en"),
    }


def after_answer_choices(language="en"):
    if language == "bm":
        return [
            {"key": "ask", "en": "Ask a new question", "bm": "Soalan baharu"},
            {"key": "docs", "en": "View documents", "bm": "Lihat dokumen"},
        ]
    return [
        {"key": "ask", "en": "Ask a new question", "bm": "Soalan baharu"},
        {"key": "docs", "en": "View documents", "bm": "Lihat dokumen"},
    ]


def yesno_choices():
    return [
        {"key": "yes", "en": "Yes, show options", "bm": "Ya, tunjuk pilihan"},
        {"key": "ask", "en": "Ask a new question", "bm": "Soalan baharu"},
    ]

follow_up_en_map = {
    "course_registration": "Do you want to know about add/drop course or academic calendar?",
    "add_drop_course": "Do you want to know the add/drop period or course registration rules?",
    "academic_calendar": "Do you want to know about semester dates or examination weeks?",
    "final_exam": "Do you want to check academic calendar or examination information?",
    "cgpa_gpa": "Do you want to ask about academic status or grading system?",
    "academic_regulation": "Do you want to ask about GPA, CGPA, or course registration rules?",
    "graduation": "Do you want to know about graduation eligibility or convocation information?",
    "fee_payment": "Do you want to check tuition fee details or payment methods?",
    "contact_ppa": "Do you want contact information for another university department?",
    "student_bulletin": "Do you want to check university announcements or academic notices?"
}

follow_up_bm_map = {
    "course_registration": "Adakah anda mahu tahu tentang tambah/gugur kursus atau kalendar akademik?",
    "add_drop_course": "Adakah anda mahu tahu tempoh tambah/gugur atau peraturan pendaftaran kursus?",
    "academic_calendar": "Adakah anda mahu tahu tentang tarikh semester atau minggu peperiksaan?",
    "final_exam": "Adakah anda mahu semak kalendar akademik atau maklumat peperiksaan?",
    "cgpa_gpa": "Adakah anda mahu bertanya tentang status akademik atau sistem gred?",
    "academic_regulation": "Adakah anda mahu bertanya tentang GPA, CGPA, atau peraturan pendaftaran kursus?",
    "graduation": "Adakah anda mahu tahu tentang kelayakan graduasi atau maklumat konvokesyen?",
    "fee_payment": "Adakah anda mahu semak maklumat yuran pengajian atau kaedah bayaran?",
    "contact_ppa": "Adakah anda mahu maklumat hubungan jabatan universiti yang lain?",
    "student_bulletin": "Adakah anda mahu semak pengumuman universiti atau hebahan akademik?"
}

yes_words = ["yes", "y", "yeah", "sure", "ok", "okay", "boleh", "ya", "yup"]

documents_df = pd.read_csv("documents.csv")
web_sources_path = BASE_DIR / "academic_web_sources.csv"
if web_sources_path.exists():
    web_sources_df = pd.read_csv(web_sources_path)
    documents_df = pd.concat([documents_df, web_sources_df], ignore_index=True, sort=False)
else:
    web_sources_df = pd.DataFrame()

def resolve_document_path(file_path):
    if pd.isna(file_path) or not str(file_path).strip() or str(file_path).strip().lower() == "nan":
        return None

    path = Path(str(file_path).strip())
    if not path.is_absolute():
        path = BASE_DIR / path

    return path if path.exists() else None

def get_last_document_file():
    file_path = conversation_context.get("last_document_file")
    resolved_path = resolve_document_path(file_path)

    if resolved_path is None:
        return None

    return resolved_path

def get_document_summary(row, language):
    document_name = str(row.get("document_name", ""))
    summary = str(row.get("summary", ""))
    if document_name.startswith("Tuition Fee Structure "):
        faculty_code = document_name.replace("Tuition Fee Structure ", "").strip()
        if language != "bm":
            return (
                f"International undergraduate tuition fee structure for {faculty_code} "
                "session 2025/2026, including the total tuition fee for each programme."
            )

        return (
            f"Dokumen yuran pengajian antarabangsa sesi 2025/2026 untuk {faculty_code}, "
            "termasuk jumlah yuran setiap program."
        )

    en_summaries = {
        "Academic Calendar": "This academic calendar document for the 2026/2027 session contains semester dates, lecture weeks, holidays, revision week and examination weeks.",
        "Academic Regulation": "This document contains academic regulations, course registration rules, add/drop procedures, GPA, CGPA and examination regulations.",
        "Final Examination Information": "This page provides final examination information, examination timetable and examination procedures.",
        "Graduation Information": "This page provides graduation and convocation information for UTHM students.",
        "Tuition Fee Information": "This page provides tuition fee and payment information for students.",
        "PPA Contact Directory": "This page provides official contact information for the Academic Management Office.",
    }

    if language != "bm":
        return en_summaries.get(document_name, summary)

    bm_summaries = {
        "Academic Calendar": "Dokumen ini mengandungi tarikh semester, minggu kuliah, cuti, minggu ulang kaji dan minggu peperiksaan.",
        "Academic Regulation": "Dokumen ini mengandungi peraturan akademik, pendaftaran kursus, prosedur tambah/gugur, GPA, CGPA dan peraturan peperiksaan.",
        "Final Examination Information": "Halaman ini menyediakan maklumat peperiksaan akhir, jadual peperiksaan dan prosedur peperiksaan.",
        "Graduation Information": "Halaman ini menyediakan maklumat graduasi dan konvokesyen untuk pelajar UTHM.",
        "Tuition Fee Information": "Halaman ini menyediakan maklumat yuran pengajian dan bayaran untuk pelajar.",
        "PPA Contact Directory": "Halaman ini menyediakan maklumat hubungan rasmi Pejabat Pengurusan Akademik.",
    }

    return bm_summaries.get(document_name, summary)

def get_document_display_name(document_name, language):
    if language != "bm":
        return document_name

    if str(document_name).startswith("Tuition Fee Structure "):
        faculty_code = str(document_name).replace("Tuition Fee Structure ", "").strip()
        return f"Struktur Yuran Pengajian {faculty_code}"

    bm_names = {
        "Academic Calendar": "Kalendar Akademik",
        "Academic Calendar 2025/2026 (English)": "Kalendar Akademik 2025/2026 (English)",
        "Academic Calendar 2025/2026 (BM)": "Kalendar Akademik 2025/2026 (BM)",
        "Takwim Mesyuarat Senat 2026": "Takwim Mesyuarat Senat 2026",
        "Takwim Mesyuarat JPA 2026": "Takwim Mesyuarat JPA 2026",
        "Jadual Kerja Pelajar Semester I 2026/2027": "Jadual Kerja Pelajar Semester I 2026/2027",
        "Jadual Kerja Pelajar Semester Khas 2026/2027": "Jadual Kerja Pelajar Semester Khas 2026/2027",
        "Manual Pendaftaran Kursus SMAP AUTOREG": "Manual Pendaftaran Kursus SMAP AUTOREG",
        "Academic Regulation": "Peraturan Akademik",
        "Final Examination Information": "Maklumat Peperiksaan Akhir",
        "Graduation Information": "Maklumat Graduasi",
        "Tuition Fee Information": "Maklumat Yuran Pengajian",
        "PPA Contact Directory": "Direktori Hubungan PPA",
    }

    return bm_names.get(document_name, document_name)

SHORT_FORM_MAP = {
    "berpa": "berapa",
    "brapa": "berapa",
    "bape": "berapa",
    "ape": "apa",
    "mcm": "macam",
    "cm": "macam",
    "mna": "mana",
    "mnn": "mana",
    "mn": "mana",
    "nk": "nak",
    "nakkk": "nak",
    "dftar": "daftar",
    "dftr": "daftar",
    "daft": "daftar",
    "rgister": "register",
    "regster": "register",
    "registerr": "register",
    "reg": "register",
    "subj": "subjek",
    "sbj": "subjek",
    "sbjct": "subject",
    "subjct": "subject",
    "subjectt": "subject",
    "sbjek": "subjek",
    "sjk": "subjek",
    "sem": "semester",
    "semster": "semester",
    "pengjian": "pengajian",
    "pengajain": "pengajian",
    "akdemik": "akademik",
    "akademk": "akademik",
    "klander": "kalendar",
    "kalender": "kalendar",
    "calender": "calendar",
    "doc": "document",
    "docs": "document",
    "dokument": "dokumen",
    "dokumn": "dokumen",
    "transkrp": "transkrip",
    "smap": "smap",
    "jadual": "jadual",
    "jdual": "jadual",
    "jdual": "jadual",
    "peperiksaan": "peperiksaan",
    "exam": "exam",
    "exm": "exam",
    "xam": "exam",
    "finals": "final",
    "konvo": "konvokesyen",
    "grad": "graduation",
    "graduasi": "graduasi",
    "yuran": "yuran",
    "yrn": "yuran",
    "fee": "fee",
    "fees": "fee",
    "bayr": "bayar",
    "byr": "bayar",
    "tgguh": "tangguh",
    "tanggoh": "tangguh",
    "ppa": "ppa",
    "cgpa": "cgpa",
    "gpa": "gpa",
    "anugrah": "anugerah",
    "angrah": "anugerah",
    "anugra": "anugerah",
    "nc": "naib canselor",
}

def clean_text(text):
    text = str(text).lower()
    text = re.sub(r"[^a-zA-Z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    words = [SHORT_FORM_MAP.get(word, word) for word in text.strip().split()]
    return " ".join(words)

df["clean_question"] = df["question"].apply(clean_text)
tuition_fees_path = BASE_DIR / "tuition_fees.csv"
tuition_df = pd.read_csv(tuition_fees_path) if tuition_fees_path.exists() else pd.DataFrame()

if not tuition_df.empty:
    tuition_df["clean_program_name"] = tuition_df["program_name"].apply(clean_text)
    tuition_df["clean_faculty_code"] = tuition_df["faculty_code"].astype(str).str.lower()

TUITION_PROGRAM_CODES = (
    set(tuition_df["program_code"].astype(str).str.lower())
    if not tuition_df.empty
    else set()
)
TUITION_FACULTY_CODES = (
    set(tuition_df["faculty_code"].astype(str).str.lower())
    if not tuition_df.empty
    else set()
)

EXACT_QUESTION_MAP = {
    row["clean_question"]: row
    for _, row in df.iterrows()
}

DATASET_MATCH_THRESHOLD = 0.85
MODEL_CONFIDENCE_THRESHOLD = 0.55
SUGGESTION_MATCH_THRESHOLD = 0.55

ACADEMIC_KEYWORDS = {
    "akademik", "academic", "kursus", "course", "subjek", "subject",
    "daftar", "register", "registration", "yuran", "fee", "tuition",
    "exam", "peperiksaan", "jadual", "schedule", "calendar", "kalendar",
    "gpa", "cgpa", "graduation", "graduasi", "konvokesyen", "convocation",
    "ppa", "smap", "muet", "ptptn", "dokumen", "document", "borang",
    "form", "sijil", "certificate", "transkrip", "transcript", "surat",
    "pengesahan", "verification", "pengajian", "semester", "kaunter",
    "counter", "kemasukan", "admission", "program", "kuliah", "lecture",
    "senat", "senate", "jpa", "spak", "tcis", "library", "anugerah", "award",
    "diraja", "canselor", "alumni", "psm", "ritec", "tokoh", "pingat",
    "kredit", "credit", "transfer", "pindah", "dekan", "dean", "syarat",
    "peraturan", "regulation", "kedudukan", "standing"
}

def token_overlap_ratio(user_text, dataset_text):
    user_tokens = set(user_text.split())
    dataset_tokens = set(dataset_text.split())

    if not user_tokens or not dataset_tokens:
        return 0

    return len(user_tokens & dataset_tokens) / len(user_tokens)

def find_dataset_match(cleaned_input):
    if cleaned_input in EXACT_QUESTION_MAP:
        return EXACT_QUESTION_MAP[cleaned_input], 1.0

    best_row = None
    best_score = 0
    input_tokens = set(cleaned_input.split())

    for _, row in df.iterrows():
        dataset_question = row["clean_question"]
        sequence_score = SequenceMatcher(None, cleaned_input, dataset_question).ratio()
        overlap_score = token_overlap_ratio(cleaned_input, dataset_question)
        score = (sequence_score * 0.75) + (overlap_score * 0.25)
        dataset_tokens = set(dataset_question.split())

        if len(input_tokens) >= 2 and input_tokens.issubset(dataset_tokens):
            score = max(score, 0.86)

        if score > best_score:
            best_score = score
            best_row = row

    if best_score >= DATASET_MATCH_THRESHOLD:
        return best_row, best_score

    return None, best_score

def score_dataset_question(cleaned_input, dataset_question):
    input_tokens = set(cleaned_input.split())
    dataset_tokens = set(dataset_question.split())
    sequence_score = SequenceMatcher(None, cleaned_input, dataset_question).ratio()
    overlap_score = token_overlap_ratio(cleaned_input, dataset_question)
    score = (sequence_score * 0.75) + (overlap_score * 0.25)

    if len(input_tokens) >= 2 and input_tokens.issubset(dataset_tokens):
        score = max(score, 0.86)

    return score

def find_dataset_suggestions(cleaned_input, limit=3):
    suggestions = []
    seen_intents = set()

    for _, row in df.iterrows():
        score = score_dataset_question(cleaned_input, row["clean_question"])

        if score < SUGGESTION_MATCH_THRESHOLD:
            continue

        intent = row["intent"]
        if intent in seen_intents:
            continue

        suggestions.append((score, row))
        seen_intents.add(intent)

    suggestions.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in suggestions[:limit]]

def is_academic_like(cleaned_input):
    tokens = set(cleaned_input.split())
    return bool(tokens & (ACADEMIC_KEYWORDS | TUITION_PROGRAM_CODES | TUITION_FACULTY_CODES))

def format_fee_amount(amount):
    amount = str(amount).strip()
    return amount if amount.startswith("RM") else f"RM {amount}"

def tuition_query_has_fee_word(cleaned_input):
    fee_words = [
        "yuran", "fee", "tuition", "pengajian", "bayaran",
        "berapa", "amount", "total", "cost", "kos"
    ]
    return contains_any(cleaned_input, fee_words)

def build_single_tuition_response(row, user_input):
    language = detect_language(user_input)
    program_code = str(row["program_code"])
    faculty_code = str(row["faculty_code"])
    program_name = str(row["program_name"])
    duration = str(row.get("duration_semesters", "")).strip()
    amount = format_fee_amount(row["total_tuition_fee_rm"])
    source_file = str(row.get("source_file", "")).strip()

    conversation_context["last_intent"] = "tuition_fee_program"
    conversation_context["last_language"] = language
    conversation_context["last_suggestions"] = []

    duration_line_bm = f"Tempoh pengajian: {duration} semester\n" if duration else ""
    duration_line_en = f"Study duration: {duration} semesters\n" if duration else ""
    set_ui_choices("after", after_answer_choices(language))

    if language == "bm":
        return (
            f"Jumlah yuran pengajian bagi program {program_code} ({faculty_code}) ialah {amount}.\n\n"
            f"Program: {program_name}\n"
            f"{duration_line_bm}"
            f"Sumber dokumen: {source_file}\n\n"
            f"Jika anda mahu fail PDF, taip: dokumen yuran {faculty_code}"
        )

    return (
        f"The total tuition fee for {program_code} ({faculty_code}) is {amount}.\n\n"
        f"Program: {program_name}\n"
        f"{duration_line_en}"
        f"Source document: {source_file}\n\n"
        f"To receive the PDF file, type: {faculty_code} fee document"
    )

def build_faculty_tuition_response(faculty_code, rows, user_input):
    language = detect_language(user_input)
    rows = rows.sort_values("program_code")

    conversation_context["last_intent"] = "tuition_fee_program"
    conversation_context["last_language"] = language
    conversation_context["last_suggestions"] = []

    lines = [
        f"- {row['program_code']}: {format_fee_amount(row['total_tuition_fee_rm'])}"
        for _, row in rows.iterrows()
    ]
    source_file = str(rows.iloc[0].get("source_file", "")).strip()
    set_ui_choices("after", after_answer_choices(language))

    if language == "bm":
        return (
            f"Ringkasan yuran pengajian {faculty_code}:\n\n"
            + "\n".join(lines)
            + f"\n\nSumber dokumen: {source_file}\n"
            + f"Taip yuran <kod program> untuk detail, contoh: yuran {rows.iloc[0]['program_code']}.\n"
            + f"Untuk fail PDF, taip: dokumen yuran {faculty_code}"
        )

    return (
        f"Tuition fee summary for {faculty_code}:\n\n"
        + "\n".join(lines)
        + f"\n\nSource document: {source_file}\n"
        + f"Type fee <programme code> for details, for example: fee {rows.iloc[0]['program_code']}.\n"
        + f"For the PDF file, type: {faculty_code} fee document"
    )


def build_current_tuition_document_response(user_input):
    """Route exact fee requests to the current official local/overseas PDFs."""
    language = detect_language(user_input)
    conversation_context["last_intent"] = "tuition_fee_document"
    conversation_context["last_language"] = language
    conversation_context["last_suggestions"] = []
    set_ui_choices(
        "after",
        [
            {
                "key": "fees",
                "en": "Open 2026/2027 fee documents",
                "bm": "Buka dokumen yuran 2026/2027",
            },
            {"key": "menu", "en": "Main menu", "bm": "Menu utama"},
        ],
    )

    if language == "bm":
        return (
            "Untuk kadar yuran rasmi sesi 2026/2027 bagi pelajar tempatan dan "
            "antarabangsa, sila buka dokumen yuran di bawah. Pilih fakulti atau "
            "program Sarjana, PhD, atau Diploma anda untuk jadual lengkap."
        )

    return (
        "For the official 2026/2027 local and international tuition rates, "
        "open the fee documents below and select your faculty or postgraduate "
        "or diploma programme for the complete table."
    )


def search_tuition_fee(user_input):
    cleaned_input = clean_text(user_input)
    tokens = set(cleaned_input.split())
    has_fee_word = tuition_query_has_fee_word(cleaned_input)
    program_tokens = tokens & TUITION_PROGRAM_CODES
    faculty_tokens = tokens & TUITION_FACULTY_CODES
    current_rate_terms = {
        "tempatan", "local", "antarabangsa", "international",
        "2026", "2027", "terkini", "current",
    }

    # The historical CSV only contains earlier international summaries. Direct
    # exact rate requests to the new official PDFs rather than returning an
    # outdated amount.
    if (program_tokens or faculty_tokens) and (
        has_fee_word or bool(tokens & current_rate_terms)
    ):
        last_prediction["intent"] = "tuition_fee_document"
        last_prediction["confidence"] = 1.0
        return build_current_tuition_document_response(user_input)

    if tuition_df.empty:
        return None

    if program_tokens:
        program_code = sorted(program_tokens)[0].upper()
        matched = tuition_df[tuition_df["program_code"].astype(str).str.casefold() == program_code.casefold()]
        if not matched.empty and (has_fee_word or len(tokens) <= 4 or faculty_tokens):
            last_prediction["intent"] = "tuition_fee_program"
            last_prediction["confidence"] = 1.0
            return build_single_tuition_response(matched.iloc[0], user_input)

    if faculty_tokens and has_fee_word:
        faculty_code = sorted(faculty_tokens)[0].upper()
        matched = tuition_df[tuition_df["faculty_code"].astype(str).str.casefold() == faculty_code.casefold()]
        if not matched.empty:
            last_prediction["intent"] = "tuition_fee_faculty"
            last_prediction["confidence"] = 1.0
            return build_faculty_tuition_response(faculty_code, matched, user_input)

    if not has_fee_word:
        return None

    best_row = None
    best_score = 0

    for _, row in tuition_df.iterrows():
        score = score_dataset_question(cleaned_input, row["clean_program_name"])
        if score > best_score:
            best_score = score
            best_row = row

    if best_row is not None and best_score >= 0.68:
        last_prediction["intent"] = "tuition_fee_program"
        last_prediction["confidence"] = best_score
        return build_single_tuition_response(best_row, user_input)

    return None

def is_unsupported_subsidy_fee_query(cleaned_input):
    fee_words = {"yuran", "fee", "tuition", "pengajian", "bayaran"}
    subsidy_words = {
        "subsidi", "subsidy", "subsidized", "subsidised",
        "kerajaan", "government", "ditolak", "tolak", "after"
    }
    tokens = set(cleaned_input.split())
    return bool(tokens & fee_words) and bool(tokens & subsidy_words)

def build_missing_official_source_response(user_input):
    language = detect_language(user_input)
    last_prediction["intent"] = None
    last_prediction["confidence"] = 0
    set_ui_choices("after", after_answer_choices(language))

    if language == "bm":
        return (
            "Maaf, saya belum mempunyai sumber rasmi yang cukup untuk menjawab soalan itu dengan tepat.\n\n"
            "Untuk maklumat fakta seperti yuran selepas ditolak subsidi kerajaan, sistem perlu ada "
            "dokumen atau data rasmi terlebih dahulu. Jika dokumen rasmi dimasukkan ke dalam sistem, "
            "saya boleh jawab berdasarkan sumber tersebut."
        )

    return (
        "Sorry, I do not have enough official source data to answer that accurately.\n\n"
        "For factual information such as tuition fees after government subsidy, the system needs "
        "an official document or verified data first. Once the official data is added, I can answer "
        "based on that source."
    )

def build_suggestion_response(suggestions, user_input):
    language = detect_language(user_input)
    conversation_context["last_suggestions"] = [row.to_dict() for row in suggestions]
    conversation_context["last_intent"] = "suggestion_request"
    conversation_context["last_language"] = language
    last_prediction["intent"] = "suggestion_request"
    last_prediction["confidence"] = max(
        score_dataset_question(clean_text(user_input), row["clean_question"])
        for row in suggestions
    )

    if language == "bm":
        lines = ["Saya belum pasti soalan anda. Mungkin maksud anda:\n"]
        for index, row in enumerate(suggestions, start=1):
            lines.append(f"{index}. {row['question']}")
        lines.append("\nSila ketik nombor di bawah, atau tulis semula soalan dengan lebih jelas.")
        set_ui_choices(
            "suggestion",
            [{"key": str(index), "en": row["question"], "bm": row["question"]} for index, row in enumerate(suggestions, start=1)],
        )
        return "\n".join(lines)

    lines = ["I am not fully sure what you mean. Did you mean:\n"]
    for index, row in enumerate(suggestions, start=1):
        lines.append(f"{index}. {row['question']}")
    lines.append("\nPlease tap a number below, or rephrase your question.")
    set_ui_choices(
        "suggestion",
        [{"key": str(index), "en": row["question"], "bm": row["question"]} for index, row in enumerate(suggestions, start=1)],
    )
    return "\n".join(lines)

def detect_language(text):

    bm_words = {
        "macam", "mcm", "mana", "nak", "nk", "apa", "apakah", "boleh", "tak", "x",
        "ke", "kalau", "kalu", "beri", "bagi", "senaraikan", "semua", "soalan",
        "jawapan", "sila", "tolong", "bantuan", "terima", "kasih", "hendak",
        "saya", "sy", "bolehkah", "adakah", "siapa", "pukul", "bagaimana", "bila",
        "berapa", "kenapa", "mengapa", "dimana", "di", "dan", "untuk", "utk",
        "dengan", "dgn", "yang", "yg", "ini", "itu", "atau", "dalam", "dari",
        "kursus", "subjek", "jadual", "peperiksaan", "graduasi", "bergraduat",
        "yuran", "pendaftaran", "daftar", "peraturan", "akademik", "permohonan",
        "mohon", "kemasukan", "kaunter", "perkhidmatan", "tawaran", "lepasan",
        "bekerja", "sepenuh", "masa", "kata", "laluan", "hubungi", "alamat",
        "emel", "faks", "kuliah", "graduan", "pengecualian", "sijil", "transkrip",
        "penganugerahan", "gunasama", "guna", "senat", "syarat", "antarabangsa",
        "warganegara", "tarik", "diri", "berhenti", "tangguh", "pindah", "kredit",
        "hutang", "kesihatan", "surat", "pengesahan", "aplikasi", "pakaian",
        "pemakaian", "etika", "baju", "dekan", "diraja", "canselor", "anugerah",
        "gugur", "tambah", "rayuan", "semak", "gred", "pengajian", "tempoh",
        "kehadiran", "ulang", "borang", "dokumen", "kalendar", "takwim", "cara",
        "prosedur", "bayar", "bayaran", "nombor", "pejabat", "telefon", "dpt",
        "dapat", "kelas", "pertama", "kedua", "pelajar"
    }

    en_words = {
        "what", "how", "when", "where", "why", "who", "which", "can", "could",
        "would", "should", "is", "are", "was", "were", "do", "does", "did",
        "the", "to", "for", "of", "in", "on", "at", "from", "with", "about",
        "please", "help", "need", "want", "apply", "transfer", "credit",
        "course", "subject", "register", "registration", "withdraw", "withdrawal",
        "defer", "deferment", "quit", "stop", "study", "exam", "examination",
        "timetable", "schedule", "calendar", "grade", "appeal", "review",
        "tuition", "fee", "fees", "payment", "graduation", "graduate",
        "convocation", "requirement", "requirements", "eligibility", "duration",
        "minimum", "maximum", "hours", "hour", "exemption", "letter",
        "verification", "transcript", "certificate", "dress", "code", "attire",
        "award", "dean", "royal", "chancellor", "vice", "honours", "first",
        "class", "contact", "standing", "probation", "attendance", "repeat",
        "upgrade", "student", "information", "update", "report", "duty", "post"
    }

    tokens = set(re.findall(r"\b[a-z]+\b", text.lower()))
    bm_hits = len(tokens & bm_words)
    en_hits = len(tokens & en_words)

    if bm_hits > en_hits:
        return "bm"
    if en_hits > bm_hits:
        return "en"
    if bm_hits > 0:
        return "bm"
    return "en"

def contains_any(text, keywords):
    return any(keyword in text for keyword in keywords)

INTENT_HEADER_MAP = {
    "course_registration": {
        "bm": "📝 **PANDUAN PENDAFTARAN KURSUS UTHM**",
        "en": "📝 **UTHM COURSE REGISTRATION GUIDE**",
    },
    "add_drop_course": {
        "bm": "🔄 **PROSEDUR TAMBAH & GUGUR KURSUS**",
        "en": "🔄 **ADD & DROP COURSE PROCEDURES**",
    },
    "academic_calendar": {
        "bm": "📅 **KALENDAR AKADEMIK RASMI UTHM**",
        "en": "📅 **OFFICIAL UTHM ACADEMIC CALENDAR**",
    },
    "final_exam": {
        "bm": "📋 **MAKLUMAT PEPERIKSAAN AKHIR UTHM**",
        "en": "📋 **FINAL EXAMINATION INFORMATION**",
    },
    "cgpa_gpa": {
        "bm": "📊 **SISTEM PENILAIAN GRED, GPA & CGPA**",
        "en": "📊 **GRADING SYSTEM, GPA & CGPA GUIDELINES**",
    },
    "academic_regulation": {
        "bm": "⚖️ **PERATURAN AKADEMIK UNIVERSITI**",
        "en": "⚖️ **ACADEMIC REGULATIONS LIBRARY**",
    },
    "graduation": {
        "bm": "🎓 **MAKLUMAT GRADUASI & KONVOKESYEN**",
        "en": "🎓 **GRADUATION & CONVOCATION INFORMATION**",
    },
    "fee_payment": {
        "bm": "💳 **STRUKTUR YURAN & KAEDAH BAYARAN**",
        "en": "💳 **TUITION FEES & PAYMENT METHODS**",
    },
    "contact_ppa": {
        "bm": "🏛️ **DIREKTORI HUBUNGAN PEJABAT PPA**",
        "en": "🏛️ **PPA ACADEMIC OFFICE DIRECTORY**",
    },
    "deans_award": {
        "bm": "🏆 **SYARAT ANUGERAH DEKAN (DEAN'S LIST)**",
        "en": "🏆 **DEAN'S LIST AWARD REQUIREMENTS**",
    },
    "anugerah_diraja": {
        "bm": "👑 **ANUGERAH PELAJAR DIRAJA UTHM**",
        "en": "👑 **UTHM ROYAL STUDENT AWARD**",
    },
    "anugerah_canselor": {
        "bm": "🎖️ **ANUGERAH CANSELOR UTHM**",
        "en": "🎖️ **CHANCELLOR AWARD GUIDELINES**",
    },
    "degree_classification": {
        "bm": "📜 **KLASIFIKASI KELAS IJAZAH SARJANA MUDA**",
        "en": "📜 **BACHELOR DEGREE CLASSIFICATIONS**",
    },
    "credit_transfer": {
        "bm": "🎓 **PANDUAN PINDAH KREDIT & PENGECUALIAN**",
        "en": "🎓 **CREDIT TRANSFER & EXEMPTION GUIDE**",
    },
    "special_exam_appeal": {
        "bm": "📑 **PEPERIKSAAN KHAS & RAYUAN SEMAKAN GRED**",
        "en": "📑 **SPECIAL EXAM & GRADE REVIEW APPEAL**",
    },
    "ppa_muet_info": {
        "bm": "🎯 **SYARAT & MAKLUMAT MUET UTHM**",
        "en": "🎯 **UTHM MUET REQUIREMENTS & INFO**",
    },
    "ppa_ptptn_exemption": {
        "bm": "💰 **PENGECUALIAN BAYARAN BALIK PTPTN**",
        "en": "💰 **PTPTN LOAN REPAYMENT EXEMPTION**",
    },
    "etika_pemakaian": {
        "bm": "👔 **PANDUAN ETIKA PEMAKAIAN PELAJAR**",
        "en": "👔 **STUDENT DRESS CODE & ATTIRE ETHICS**",
    },
    "study_duration": {
        "bm": "⏳ **TEMPOH PENGAJIAN MAKSIMUM & MINIMUM**",
        "en": "⏳ **STUDY DURATION REQUIREMENTS**",
    },
}

def build_response_from_row(row, user_input):

    language = detect_language(user_input)
    cleaned_input = clean_text(user_input)
    if cleaned_input.isdigit() or cleaned_input in yes_words:
        language = conversation_context.get("last_language", language)

    conversation_context["last_suggestions"] = []

    if language == "bm":
        response = row.get("response_bm", "")
    else:
        response = row.get("response_en", "")

    if not response:
        response = "Maaf, saya tidak mempunyai maklumat untuk soalan ini." if language == "bm" else "Sorry, I do not have information for this question yet."

    intent = row.get("intent", "")
    header_info = INTENT_HEADER_MAP.get(intent)
    if header_info:
        header_text = header_info.get(language, header_info.get("en"))
        formatted_response = f"{header_text}\n\n📌 **Penerangan / Details:**\n{response}" if language == "bm" else f"{header_text}\n\n📌 **Details & Information:**\n{response}"
    else:
        formatted_response = f"📌 **Maklumat Akademik UTHM:**\n{response}" if language == "bm" else f"📌 **UTHM Academic Information:**\n{response}"

    source_url = row.get("source_url", "")
    if source_url:
        if language == "bm":
            formatted_response += f"\n\n🔗 **Pautan Rasmi / Portal:**\n{source_url}"
        else:
            formatted_response += f"\n\n🔗 **Official Portal / Source:**\n{source_url}"

    if language == "bm":
        follow_up = follow_up_bm_map.get(
            intent,
            "Adakah anda mahu bertanya soalan akademik yang lain?"
        )
        formatted_response += f"\n\n💡 **Soalan Berkaitan:**\n{follow_up}"
    else:
        follow_up = follow_up_en_map.get(
            intent,
            "Do you want to ask another academic question?"
        )
        formatted_response += f"\n\n💡 **Related Question:**\n{follow_up}"

    conversation_context["last_intent"] = intent
    conversation_context["last_language"] = language

    if intent in FOLLOW_UP_OPTIONS:
        set_ui_choices("yesno", yesno_choices())
    else:
        set_ui_choices("after", after_answer_choices(language))

    return formatted_response

def build_response(intent, user_input):
    intent_rows = df[df["intent"] == intent]

    if not intent_rows.empty:
        return build_response_from_row(intent_rows.iloc[0], user_input)

    language = detect_language(user_input)
    return "Maaf, saya tidak mempunyai maklumat untuk soalan ini." if language == "bm" else "Sorry, I do not have information for this question yet."

def get_option_message(last_intent, language="en"):
    options = FOLLOW_UP_OPTIONS.get(last_intent)
    if not options:
        set_ui_choices("after", after_answer_choices(language))
        if language == "bm":
            return "Baik. Sila taip soalan akademik seterusnya, atau ketik butang di bawah."
        return "Sure. Please type your next academic question, or tap a button below."

    set_ui_choices("followup", options)
    if language == "bm":
        lines = ["Baik. Anda boleh pilih salah satu pilihan ini:\n"]
        for option in options:
            lines.append(f"{option['key']}. {option['bm']}")
        lines.append("\nSila ketik nombor di bawah.")
        return "\n".join(lines)

    lines = ["Sure. You can choose one of these options:\n"]
    for option in options:
        lines.append(f"{option['key']}. {option['en']}")
    lines.append("\nPlease tap a number below.")
    return "\n".join(lines)

def handle_context_follow_up(cleaned_input, last_intent, user_input):
    if last_intent is None:
        return None

    if cleaned_input in yes_words:
        language = conversation_context.get("last_language", detect_language(user_input))
        return get_option_message(last_intent, language)

    if last_intent == "add_drop_course":
        if cleaned_input == "1":
            return build_response("add_drop_period", user_input)

        if cleaned_input == "2":
            return build_response("course_registration_rules", user_input)

        if contains_any(cleaned_input, ["period", "date", "when", "timeline", "schedule"]):
            return build_response("add_drop_period", user_input)

        if contains_any(cleaned_input, ["rule", "rules", "regulation", "procedure", "requirement"]):
            return build_response("course_registration_rules", user_input)

    if last_intent == "course_registration":
        if cleaned_input == "1":
            return build_response("course_registration", user_input)

        if cleaned_input == "2":
            return build_response("add_drop_course", user_input)

        if cleaned_input == "3":
            return build_response("academic_calendar", user_input)

        if contains_any(cleaned_input, ["add", "drop", "change", "subject", "course correction"]):
            return build_response("add_drop_course", user_input)

        if contains_any(cleaned_input, ["calendar", "date", "when", "semester"]):
            return build_response("academic_calendar", user_input)

        if contains_any(cleaned_input, ["process", "register", "registration", "how"]):
            return build_response("course_registration", user_input)

    if last_intent == "academic_calendar":
        if cleaned_input == "1":
            return build_response("academic_calendar", user_input)

        if cleaned_input == "2":
            return build_response("exam_week", user_input)

        if cleaned_input == "3":
            return build_response("academic_calendar", user_input)

        if contains_any(cleaned_input, ["exam", "examination", "final"]):
            return build_response("exam_week", user_input)

        if contains_any(cleaned_input, ["semester", "start", "begin", "date"]):
            return build_response("academic_calendar", user_input)

        if contains_any(cleaned_input, ["holiday", "break", "cuti"]):
            return build_response("academic_calendar", user_input)

    if last_intent == "final_exam":
        if cleaned_input == "1":
            return build_response("final_exam", user_input)

        if cleaned_input == "2":
            return build_response("exam_week", user_input)

        if cleaned_input == "3":
            return build_response("ppa_final_exam_schedule", user_input)

        if contains_any(cleaned_input, ["timetable", "schedule"]):
            return build_response("final_exam", user_input)

        if contains_any(cleaned_input, ["week", "date", "when"]):
            return build_response("exam_week", user_input)

        if contains_any(cleaned_input, ["information", "info", "guideline"]):
            return build_response("final_exam", user_input)

    if last_intent == "graduation":
        if cleaned_input == "1":
            return build_response("graduation_eligibility", user_input)

        if cleaned_input == "2":
            return build_response("convocation", user_input)

        if contains_any(cleaned_input, ["eligibility", "eligible", "requirement", "graduate"]):
            return build_response("graduation_eligibility", user_input)

        if contains_any(cleaned_input, ["convocation", "ceremony"]):
            return build_response("graduation", user_input)

    if last_intent == "fee_payment":
        if cleaned_input == "1":
            return build_response("fee_payment", user_input)

        if cleaned_input == "2":
            return build_response("fee_payment", user_input)

        if contains_any(cleaned_input, ["tuition", "fee", "amount", "details"]):
            return build_response("fee_payment", user_input)

        if contains_any(cleaned_input, ["pay", "payment", "method", "online"]):
            return build_response("fee_payment", user_input)

    if last_intent == "cgpa_gpa":
        if cleaned_input == "1":
            return build_response("academic_status", user_input)
        if cleaned_input == "2":
            return build_response("academic_regulation", user_input)
        if contains_any(cleaned_input, ["status", "kedudukan"]):
            return build_response("academic_status", user_input)
        if contains_any(cleaned_input, ["regulation", "peraturan", "rule"]):
            return build_response("academic_regulation", user_input)

    if last_intent == "academic_regulation":
        if cleaned_input == "1":
            return build_response("cgpa_gpa", user_input)
        if cleaned_input == "2":
            return build_response("course_registration_rules", user_input)
        if contains_any(cleaned_input, ["gpa", "cgpa", "grade"]):
            return build_response("cgpa_gpa", user_input)
        if contains_any(cleaned_input, ["register", "registration", "pendaftaran"]):
            return build_response("course_registration_rules", user_input)

    return None

def search_document(user_input):
    cleaned_input = clean_text(user_input)
    language = detect_language(user_input)

    # Never intercept general question topics
    topic_safeguards = [
        "pakaian", "pemakaian", "dress code", "anugerah", "award", "dekan", "diraja",
        "canselor", "gpa", "cgpa", "daftar", "kursus", "pindah kredit", "peperiksaan",
        "yuran", "graduasi", "konvokesyen"
    ]
    if any(topic in cleaned_input for topic in topic_safeguards):
        # Unless user explicitly asked to download or fetch a specific form/PDF
        if not any(dl in cleaned_input for dl in ["borang", "download", "muat turun", "fail pdf"]):
            return None

    document_words = [
        "document", "file", "pdf", "download",
        "dokumen", "fail", "muat turun",
        "borang", "form", "sijil", "transkrip",
        "certificate", "transcript",
        "kertas kerja", "senat", "jpa", "template",
        "templat", "memo"
    ]

    if not any(re.search(r'\b' + re.escape(word) + r'\b', cleaned_input) for word in document_words):
        return None

    # For high-specificity student services, use the official PPA page rather
    # than allowing a broad navigation-page summary to win the document match.
    if set(cleaned_input.split()) & {"transkrip", "transcript", "certificate", "sijil"}:
        official_source_response = search_official_web_source(user_input)
        if official_source_response:
            return official_source_response

    best_row = None
    best_score = 0

    for _, row in documents_df.iterrows():
        keywords = str(row["keywords"]).lower().split(",")

        for keyword in keywords:
            keyword = clean_text(keyword.strip())
            if not keyword:
                continue

            keyword_tokens = set(keyword.split())
            input_tokens = set(cleaned_input.split())
            overlap = len(keyword_tokens & input_tokens)
            score = overlap / max(len(keyword_tokens), 1)

            if keyword in cleaned_input:
                score += 1 if len(keyword_tokens) > 1 else 0.15

            coded_tokens = TUITION_PROGRAM_CODES | TUITION_FACULTY_CODES
            if (keyword_tokens & input_tokens & coded_tokens):
                score += 2.0

            score += min(len(keyword_tokens), 6) * 0.01

            if score > best_score:
                best_score = score
                best_row = row

    if best_row is not None and best_score >= 0.65:

        conversation_context["last_intent"] = "document_request"
        conversation_context["last_document"] = best_row["document_name"]
        conversation_context["last_document_file"] = best_row.get("file_path", "")
        conversation_context["last_language"] = language
        summary = get_document_summary(best_row, language)

        local_file = resolve_document_path(best_row.get("file_path", ""))
        source_url = str(best_row.get("source_url", "")).strip()
        source_line_bm = f"Sumber Rasmi:\n{source_url}\n\n" if source_url and not local_file else ""
        source_line_en = f"Official Source:\n{source_url}\n\n" if source_url and not local_file else ""

        if language == "bm":
            delivery_note = (
                "Saya akan hantar fail dokumen di sini."
                if local_file
                else "Fail lokal belum tersedia, sila guna pautan rasmi di bawah."
            )

            set_ui_choices(
                "yesno_doc",
                [
                    {"key": "yes", "en": "Yes, short summary", "bm": "Ya, ringkasan ringkas"},
                    {"key": "docs", "en": "View documents", "bm": "Lihat dokumen"},
                    {"key": "menu", "en": "Main menu", "bm": "Menu utama"},
                ],
            )
            return (
                f"Saya jumpa dokumen berkaitan.\n\n"
                f"Nama Dokumen: {best_row['document_name']}\n\n"
                f"Ringkasan:\n{summary}\n\n"
                f"{delivery_note}\n\n"
                f"{source_line_bm}"
                f"Adakah anda mahu ringkasan ringkas dokumen ini?"
            )

        delivery_note = (
            "I will send the document file here."
            if local_file
            else "The local file is not available yet, so please use the official link below."
        )

        set_ui_choices(
            "yesno_doc",
            [
                {"key": "yes", "en": "Yes, short summary", "bm": "Ya, ringkasan ringkas"},
                {"key": "docs", "en": "View documents", "bm": "Lihat dokumen"},
                {"key": "menu", "en": "Main menu", "bm": "Menu utama"},
            ],
        )
        return (
            f"I found a related document.\n\n"
            f"Document Name: {best_row['document_name']}\n\n"
            f"Summary:\n{summary}\n\n"
            f"{delivery_note}\n\n"
            f"{source_line_en}"
            f"Would you like a short summary of this document?"
        )

    return None


def search_official_web_source(user_input):
    """Return the most relevant catalogued official UTHM source only on a strong, specific match."""
    cleaned_input = clean_text(user_input)
    input_tokens = set(cleaned_input.split())
    award_keywords = {"anugerah", "award", "diraja", "canselor", "tokoh", "alumni", "psm", "ritec", "pingat", "dekan", "gpa", "cgpa"}
    if input_tokens & award_keywords:
        return None
    if web_sources_df.empty:
        return None

    if not is_academic_like(cleaned_input):
        return None
    if len(input_tokens) < 2:
        return None

    generic_stopwords = {
        "bilakah", "bila", "tarikh", "akhir", "tutup", "mohon", "permohonan",
        "semester", "sem", "ini", "macam", "mana", "nak", "bagaimana", "apa",
        "apakah", "di", "ke", "untuk", "yang", "dan", "atau", "dengan", "dari",
        "pada", "dalam", "uthm", "pelajar", "student", "students", "university",
        "universiti", "how", "what", "when", "where", "who", "why", "the",
        "for", "of", "in", "to", "is", "are", "can", "do", "does", "i", "my",
        "saya", "boleh", "ada", "tak", "tidak", "berapa", "sila", "tolong",
        "info", "maklumat", "information", "about", "tentang", "pasal", "apply",
    }
    meaningful_tokens = input_tokens - generic_stopwords
    if len(meaningful_tokens) < 2:
        return None

    # Align common Malay phrasing with bilingual labels on official UTHM pages.
    # Each meaningful input token can contribute AT MOST 1 concept match (no self-expansion inflation).
    query_expansions = {
        "syarat": {"requirement", "requirements", "admission"},
        "kemasukan": {"admission", "intake"},
        "jadual": {"schedule", "calendar", "timetable"},
        "waktu": {"schedule", "timetable"},
        "kuliah": {"lecture", "class"},
        "graduasi": {"graduation", "convocation", "graduate"},
        "konvokesyen": {"convocation", "graduation", "graduate"},
        "transkrip": {"transcript", "certificate"},
        "sijil": {"certificate", "transcript"},
        "peperiksaan": {"exam", "examination"},
        "yuran": {"tuition", "fee", "fees"},
    }
    program_markers = {
        "diploma", "sarjana", "bachelor", "master", "phd", "doktor",
        "fsktm", "fkaa", "fkee", "fkmp", "fptp", "fptv", "ftk", "fast",
        "bit", "bip", "bim", "bis", "biw", "fkaab", "ppd",
    }
    user_mentioned_program = bool(input_tokens & program_markers)

    best_row = None
    best_score = 0.0
    for _, row in web_sources_df.iterrows():
        doc_name_raw = str(row.get("document_name", ""))
        searchable = " ".join(
            str(row.get(column, ""))
            for column in ("document_name", "keywords")
        )
        source_tokens = set(clean_text(searchable).split())

        # Do not match specific faculty/diploma tuition PDFs unless the user named a programme/faculty.
        if (
            not user_mentioned_program
            and ("yuran" in source_tokens or "fee" in source_tokens or "fees" in source_tokens or "tuition" in source_tokens)
            and any(tag in doc_name_raw.lower() for tag in ("diploma", "kejuruteraan", "sarjana", "fakulti", "program"))
        ):
            continue

        direct_hits = 0
        concept_hits = 0
        for tok in meaningful_tokens:
            if tok in source_tokens:
                direct_hits += 1
                concept_hits += 1
            elif query_expansions.get(tok, set()) & source_tokens:
                concept_hits += 1

        coverage = concept_hits / float(len(meaningful_tokens))
        if concept_hits < 2 or coverage < 0.60:
            continue

        score = (direct_hits * 1.25) + ((concept_hits - direct_hits) * 0.85) + (coverage * 1.5)
        if str(row.get("content_type", "")) == "web_page":
            score += 0.1
        if score > best_score:
            best_row = row
            best_score = score

    if best_row is None or best_score < 2.8:
        return None

    language = detect_language(user_input)
    document_name = str(best_row.get("document_name", "UTHM Academic Information"))
    source_url = str(best_row.get("source_url", "")).strip()
    if not source_url:
        return None

    conversation_context["last_intent"] = "official_web_source"
    conversation_context["last_document"] = document_name
    conversation_context["last_document_file"] = None
    conversation_context["last_language"] = language
    conversation_context["last_suggestions"] = []
    set_ui_choices("after", after_answer_choices(language))

    if language == "bm":
        return (
            f"Saya jumpa sumber rasmi UTHM yang berkaitan: {document_name}\n\n"
            f"Sila rujuk pautan ini untuk maklumat terkini:\n{source_url}"
        )

    return (
        f"I found a relevant official UTHM source: {document_name}\n\n"
        f"Please use this link for the latest information:\n{source_url}"
    )

def get_document_detail(document_name, language="en"):
    if str(document_name).startswith("Tuition Fee Structure "):
        faculty_code = str(document_name).replace("Tuition Fee Structure ", "").strip()
        rows = tuition_df[
            tuition_df["faculty_code"].astype(str).str.casefold() == faculty_code.casefold()
        ] if not tuition_df.empty else pd.DataFrame()

        if not rows.empty:
            fee_lines = [
                f"- {row['program_code']}: {format_fee_amount(row['total_tuition_fee_rm'])}"
                for _, row in rows.sort_values("program_code").iterrows()
            ]

            if language == "bm":
                return (
                    f"Dokumen ini menyenaraikan yuran pengajian antarabangsa untuk {faculty_code}. "
                    f"Ringkasan jumlah yuran program:\n" + "\n".join(fee_lines)
                )

            return (
                f"This document lists international tuition fees for {faculty_code}. "
                f"Programme fee summary:\n" + "\n".join(fee_lines)
            )

    details_en = {
        "Academic Calendar": (
            "The 2026/2027 Academic Calendar includes important dates such as semester dates, "
            "lecture weeks, holidays, revision week and examination weeks. "
            "Semester I runs from 21 September 2026 to 31 January 2027."
        ),
        "Academic Calendar 2025/2026 (English)": (
            "The archived 2025/2026 Academic Calendar includes semester dates, "
            "lecture weeks, holidays, revision week and examination weeks."
        ),
        "Academic Calendar 2025/2026 (BM)": (
            "The archived 2025/2026 Academic Calendar (Malay version) includes semester dates, "
            "lecture weeks, holidays, revision week and examination weeks."
        ),
        "Takwim Mesyuarat Senat 2026": (
            "This Senate meeting calendar lists 2026 Senate meeting dates and paper submission deadlines."
        ),
        "Takwim Mesyuarat JPA 2026": (
            "This JPA meeting calendar lists 2026 Academic Studies Committee meeting dates and paper submission deadlines."
        ),
        "Jadual Kerja Pelajar Semester I 2026/2027": (
            "This is the official student work schedule for Semester I of academic session 2026/2027."
        ),
        "Jadual Kerja Pelajar Semester Khas 2026/2027": (
            "This is the official student work schedule for the Special Semester of academic session 2026/2027."
        ),
        "Manual Pendaftaran Kursus SMAP AUTOREG": (
            "This SMAP AUTOREG manual explains how students register courses in the official student system."
        ),
        "Academic Regulation": (
            "The Academic Regulation document includes course registration rules, add/drop procedures, "
            "GPA and CGPA information, academic status, examination rules, and graduation requirements."
        ),
        "Final Examination Information": (
            "The Final Examination Information page provides details about examination schedules, "
            "final examination procedures, and official examination announcements."
        ),
        "Graduation Information": (
            "The Graduation Information page provides details about convocation, graduation status, "
            "eligibility, and related announcements."
        ),
        "Tuition Fee Information": (
            "The Tuition Fee Information page provides details about tuition fees, payment methods, "
            "and financial information for students."
        ),
        "PPA Contact Directory": (
            "The PPA Contact Directory provides official contact details such as phone numbers, "
            "emails, and office information."
        )
    }

    details_bm = {
        "Academic Calendar": (
            "Kalendar Akademik 2026/2027 mengandungi tarikh penting seperti tarikh semester, "
            "minggu kuliah, cuti, minggu ulang kaji dan minggu peperiksaan. "
            "Semester I berlangsung 21 September 2026 hingga 31 Januari 2027."
        ),
        "Academic Calendar 2025/2026 (English)": (
            "Kalendar Akademik arkib 2025/2026 mengandungi tarikh semester, "
            "minggu kuliah, cuti, minggu ulang kaji dan minggu peperiksaan."
        ),
        "Academic Calendar 2025/2026 (BM)": (
            "Kalendar Akademik arkib 2025/2026 (versi Bahasa Melayu) mengandungi tarikh semester, "
            "minggu kuliah, cuti, minggu ulang kaji dan minggu peperiksaan."
        ),
        "Takwim Mesyuarat Senat 2026": (
            "Takwim ini menyenaraikan tarikh mesyuarat Senat 2026 dan tarikh akhir penghantaran kertas kerja."
        ),
        "Takwim Mesyuarat JPA 2026": (
            "Takwim ini menyenaraikan tarikh mesyuarat JPA 2026 dan tarikh akhir penghantaran kertas kerja."
        ),
        "Jadual Kerja Pelajar Semester I 2026/2027": (
            "Ini ialah jadual kerja rasmi pelajar bagi Semester I sesi akademik 2026/2027."
        ),
        "Jadual Kerja Pelajar Semester Khas 2026/2027": (
            "Ini ialah jadual kerja rasmi pelajar bagi Semester Khas sesi akademik 2026/2027."
        ),
        "Manual Pendaftaran Kursus SMAP AUTOREG": (
            "Manual SMAP AUTOREG menerangkan cara pelajar mendaftar kursus dalam sistem rasmi."
        ),
        "Academic Regulation": (
            "The Academic Regulation document includes course registration rules, add/drop procedures, "
            "GPA and CGPA information, academic status, examination rules, and graduation requirements."
        ),
        "Final Examination Information": (
            "The Final Examination Information page provides details about examination schedules, "
            "final examination procedures, and official examination announcements."
        ),
        "Graduation Information": (
            "The Graduation Information page provides details about convocation, graduation status, "
            "eligibility, and related announcements."
        ),
        "Tuition Fee Information": (
            "The Tuition Fee Information page provides details about tuition fees, payment methods, "
            "and financial information for students."
        ),
        "PPA Contact Directory": (
            "The PPA Contact Directory provides official contact details such as phone numbers, "
            "emails, and office information."
        )
    }

    if language == "bm":
        return details_bm.get(document_name, "Tiada ringkasan tambahan untuk dokumen ini.")

    return details_en.get(document_name, "No additional summary is available for this document.")

def get_bot_response(user_input):
    cleaned_input = clean_text(user_input)
    lower_input = user_input.lower()

    last_prediction["intent"] = None
    last_prediction["confidence"] = 0
    conversation_context["last_document_file"] = None

    is_choice = cleaned_input.isdigit() or cleaned_input in yes_words
    if not is_choice:
        conversation_context["ui_kind"] = None
        conversation_context["ui_choices"] = []

    if (
        cleaned_input.isdigit()
        and conversation_context.get("last_intent") == "suggestion_request"
        and conversation_context.get("last_suggestions")
    ):
        selected_index = int(cleaned_input) - 1
        suggestions = conversation_context.get("last_suggestions", [])

        if 0 <= selected_index < len(suggestions):
            selected_row = pd.Series(suggestions[selected_index])
            conversation_context["last_suggestions"] = []
            last_prediction["intent"] = selected_row.get("intent")
            last_prediction["confidence"] = 1.0
            return build_response_from_row(selected_row, user_input)

        language = conversation_context.get("last_language", detect_language(user_input))
        suggestions = conversation_context.get("last_suggestions", [])
        set_ui_choices(
            "suggestion",
            [{"key": str(index), "en": row["question"], "bm": row["question"]} for index, row in enumerate(suggestions, start=1)],
        )
        if language == "bm":
            return "Sila pilih nombor cadangan yang sah, atau taip semula soalan anda."

        return "Please choose a valid suggestion number, or rephrase your question."

    if conversation_context.get("last_intent") == "suggestion_request":
        conversation_context["last_suggestions"] = []
        conversation_context["last_intent"] = None

    # 1. Greeting
    if cleaned_input in ["hi", "hello", "hai", "hey", "assalamualaikum"]:
        language = "bm" if cleaned_input in ["hai", "assalamualaikum"] else detect_language(user_input)
        if language == "bm":
            return (
                "Hai! Saya chatbot sokongan akademik.\n\n"
                "Anda boleh bertanya tentang GPA, CGPA, pendaftaran kursus, peperiksaan, "
                "graduasi, peraturan akademik, bayaran yuran, atau hubungan PPA."
            )

        return (
            "Hello! I am an academic chatbot.\n\n"
            "You can ask me about GPA, CGPA, course registration, examination, "
            "graduation, academic regulation, fee payment, or PPA contact."
        )

    # 2. Thank you
    if cleaned_input in ["thank you", "thanks", "terima kasih", "tq"]:
        language = detect_language(user_input)
        if language == "bm":
            return "Sama-sama! Adakah anda mahu bertanya soalan akademik yang lain?"

        return "You're welcome! Do you want to ask another academic question?"

    # 3. Help / Menu
    if cleaned_input in ["help", "menu", "bantuan"]:
        language = detect_language(user_input)
        if language == "bm":
            return (
                "Anda boleh bertanya tentang:\n\n"
                "- GPA dan CGPA\n"
                "- Pendaftaran kursus\n"
                "- Tambah/gugur kursus\n"
                "- Peperiksaan akhir\n"
                "- Graduasi\n"
                "- Peraturan akademik\n"
                "- Bayaran yuran\n"
                "- Hubungan PPA"
            )

        return (
            "You can ask me about:\n\n"
            "- GPA and CGPA\n"
            "- Course registration\n"
            "- Add/drop course\n"
            "- Final examination\n"
            "- Graduation\n"
            "- Academic regulation\n"
            "- Fee payment\n"
            "- PPA contact"
        )

    document_response = search_document(user_input)
    if document_response:
        conversation_context["last_intent"] = "document_request"
        last_prediction["intent"] = "document_request"
        last_prediction["confidence"] = 1.0
        return document_response

    if is_unsupported_subsidy_fee_query(cleaned_input):
        return build_missing_official_source_response(user_input)

    # 0. Out of Scope Non-Academic Guardrail
    out_of_scope_triggers = [
        "pizza", "burger", "makan", "lapar", "food", "cook", "recipe", "resepi", "restoran",
        "cuaca", "weather", "hujan", "movie", "wayang", "lagu", "music", "song", "artis",
        "perdana menteri", "prime minister", "politik", "parlimen", "pilihan raya", "kerajaan",
        "economy in malaysia", "ekonomi malaysia", "saham", "crypto", "bitcoin", "forex"
    ]
    if any(trigger in cleaned_input for trigger in out_of_scope_triggers):
        if not is_academic_like(cleaned_input):
            language = detect_language(user_input)
            last_prediction["intent"] = "out_of_scope"
            last_prediction["confidence"] = 1.0
            set_ui_choices("after", after_answer_choices(language))
            if language == "bm":
                return (
                    "ℹ️ **DI LUAR SKOP AKADEMIK UTHM**\n\n"
                    "Maaf, saya adalah Pembantu AI khusus untuk hal ehwal pengurusan akademik UTHM (seperti pendaftaran kursus, kalendar akademik, semakan yuran, pindah kredit, peperiksaan, dan peraturan akademik).\n\n"
                    "💡 _Soalan anda di luar skop akademik UTHM. Sila kemukakan soalan berkaitan akademik universiti._"
                )
            return (
                "ℹ️ **OUTSIDE UTHM ACADEMIC SCOPE**\n\n"
                "I am an AI assistant specifically dedicated to UTHM academic affairs (such as course registration, tuition fees, academic calendar, credit transfer, examination rules, and student regulations).\n\n"
                "💡 _Your question is outside the scope of UTHM academic support. Please feel free to ask any university academic-related questions._"
            )

    # --- Credit Transfer / Pindah Kredit ---
    if any(term in cleaned_input for term in [
        "pindah kredit", "transfer kredit", "credit transfer", "transfer credit",
        "pengecualian kredit", "credit exemption", "exempt credit", "course exemption"
    ]):
        last_prediction["intent"] = "credit_transfer"
        last_prediction["confidence"] = 1.0
        language = detect_language(user_input)
        conversation_context["last_intent"] = "credit_transfer"
        conversation_context["last_language"] = language
        set_ui_choices("after", after_answer_choices(language))
        if language == "bm":
            return (
                "🎓 **PANDUAN & PERATURAN PINDAH KREDIT (CREDIT TRANSFER) UTHM**\n\n"
                "Berdasarkan **Peraturan Akademik UTHM (Edisi Ke-8)**, berikut adalah syarat-syarat rasmi:\n\n"
                "• 👤 **Kelayakan Pemohon:** Pelajar yang berpindah atau mempunyai kelayakan diploma/kelayakan terdahulu dari institusi yang diiktiraf Senat UTHM.\n"
                "• 📚 **Kesetaraan Silibus:** Isi kandungan kursus yang dipohon hendaklah setaraf dan sekurang-kurangnya **80% sama** dengan sukatan silibus kursus UTHM.\n"
                "• 📊 **Syarat Gred Minimum:** Memperoleh sekurang-kurangnya **Gred C (2.00) / Gred C+** daripada institusi asal.\n"
                "• 🔢 **Had Maksimum Kredit:** Jumlah pindah kredit tidak boleh melebihi **30% daripada jumlah kredit bergraduat** (atau sehingga 50% bagi program bertauliah MQA).\n"
                "• 📝 **Prosedur & Masa:** Permohonan hendaklah dibuat pada **Semester Pertama** pengajian sahaja dengan menghantar **Borang PPA 08** bersama silibus kursus ke Pejabat Pengurusan Akademik (PPA).\n\n"
                "🏛️ **Sumber Rasmi:** _Peraturan Akademik UTHM (Edisi Ke-8) • Pejabat Pengurusan Akademik (PPA)_"
            )
        return (
            "🎓 **CREDIT TRANSFER & EXEMPTION GUIDELINES (UTHM)**\n\n"
            "According to official **UTHM Academic Regulations (8th Edition)**:\n\n"
            "• 👤 **Eligibility:** Students with prior qualifications from Senate-recognised institutions with equivalent course syllabi.\n"
            "• 📚 **Syllabus Similarity:** Course content must be at least **80% identical** to the UTHM course syllabus.\n"
            "• 📊 **Minimum Grade:** Must achieve at least **Grade C (2.00) / Grade C+** in the original course.\n"
            "• 🔢 **Maximum Credit Transfer:** Must not exceed **30% of total graduation credits** (up to 50% for MQA-accredited programmes).\n"
            "• 📝 **Procedure:** Application must be submitted in the **First Semester** of study using **Borang PPA 08** accompanied by certified course syllabi to the Academic Management Office (PPA).\n\n"
            "🏛️ **Official Source:** _UTHM Academic Regulations (8th Edition) • PPA UTHM_"
        )

    # --- Course Registration Detailed Procedure ---
    if any(phrase in cleaned_input for phrase in [
        "bagaimana nak daftar subjek", "macam mana nak daftar subjek", "cara daftar kursus",
        "cara daftar subjek", "bagaimana daftar kursus", "how to register subject",
        "how student need to register", "how to register course", "registration procedure",
        "prosedur pendaftaran kursus", "bagaimana mendaftar kursus", "cara mendaftar kursus"
    ]):
        last_prediction["intent"] = "course_registration"
        last_prediction["confidence"] = 1.0
        language = detect_language(user_input)
        conversation_context["last_intent"] = "course_registration"
        conversation_context["last_language"] = language
        set_ui_choices("after", after_answer_choices(language))
        if language == "bm":
            return (
                "📝 **PROSEDUR LENGKAP PENDAFTARAN KURSUS PELAJAR UTHM**\n\n"
                "1. 🌐 **Sistem Pendaftaran (SMAP AUTOREG):**\n"
                "   Pendaftaran kursus dilakukan secara dalam talian melalui portal rasmi SMAP semasa tempoh pendaftaran:\n"
                "   🔗 https://smap.uthm.edu.my/\n\n"
                "2. ⚖️ **Had Beban Jam Kredit Semester:**\n"
                "   • **Kedudukan Baik (KB):** Minimum 12 jam kredit, Maksimum 20 jam kredit.\n"
                "   • **Kedudukan Bersyarat (KS):** Maksimum 12 jam kredit sahaja.\n\n"
                "3. 📅 **Tempoh Tambah / Gugur Kursus:**\n"
                "   • Dilakukan dalam **Minggu 1 dan Minggu 2** awal setiap semester.\n"
                "   • Penarikan diri dari kursus (Tarik Diri - TD) dibenarkan sehingga **Minggu ke-8** dengan kelulusan fakulti.\n\n"
                "4. 👨‍🏫 **Pengesahan Penasihat Akademik (PA):**\n"
                "   Pastikan senarai kursus yang didaftarkan telah disahkan oleh Penasihat Akademik anda bagi memastikan pematuhan struktur kurikulum.\n\n"
                "🏛️ **Sumber Rasmi:** _Pejabat Pengurusan Akademik (PPA) UTHM_"
            )
        return (
            "📝 **COMPLETE UTHM COURSE REGISTRATION GUIDE**\n\n"
            "1. 🌐 **Registration Portal (SMAP AUTOREG):**\n"
            "   Course registration is completed online via the SMAP portal during the designated registration period:\n"
            "   🔗 https://smap.uthm.edu.my/\n\n"
            "2. ⚖️ **Credit Hour Workload:**\n"
            "   • **Good Standing (KB):** Minimum 12 credits, Maximum 20 credits per semester.\n"
            "   • **Conditional Probation (KS):** Maximum 12 credits only.\n\n"
            "3. 📅 **Add & Drop Period:**\n"
            "   • Weeks 1 and 2 of the semester via SMAP AUTOREG.\n"
            "   • Course withdrawal (TD) is permitted up to **Week 8** subject to minimum credit balance.\n\n"
            "4. 👨‍🏫 **Academic Advisor (PA) Endorsement:**\n"
            "   Always ensure your registered course schedule is verified by your Academic Advisor.\n\n"
            "🏛️ **Official Source:** _UTHM Academic Management Office (PPA)_"
        )

    # --- General Academic Advice & Study Guidance (Flexible matching; no admin review needed) ---
    is_specific_official_lookup = any(term in cleaned_input for term in [
        "tarikh akhir", "tarikh tutup", "bila tarikh", "bilakah tarikh", "penangguhan yuran",
        "biasiswa", "scholarship", "loker", "locker", "asrama", "hostel", "borang", "denda",
        "syarat anugerah", "syarat rasmi", "berapa yuran", "jadual peperiksaan", "exam timetable",
        "pindah kredit", "credit transfer", "tarik diri", "withdraw", "rayuan gred", "appeal grade"
    ])
    is_general_advice_cue = any(cue in cleaned_input for cue in [
        "tips", "tip", "cara", "macam mana", "mcm mana", "bagaimana", "kaedah", "strategi",
        "atasi", "yakin", "motivasi", "how to", "how can", "how do i", "good ways",
        "best way", "advice", "what should", "stay motivated", "prepare for", "maintain", "strong cgpa"
    ])

    if not is_specific_official_lookup and is_general_advice_cue:
        # Category A: Dean's List / High GPA / First-Year CGPA Strategy
        if any(k in cleaned_input for k in [
            "dekan", "dean", "4 flat", "naikkan gpa", "naikkan cgpa", "strong cgpa",
            "maintain cgpa", "improve gpa", "raise gpa", "improve cgpa", "boost gpa", "first year", "semester satu"
        ]):
            last_prediction["intent"] = "general_academic_tips"
            last_prediction["confidence"] = 1.0
            language = detect_language(user_input)
            conversation_context["last_intent"] = "general_academic_tips"
            conversation_context["last_language"] = language
            set_ui_choices("after", after_answer_choices(language))
            if language == "bm":
                return (
                    "🏆 **TIPS CAPAI ANUGERAH DEKAN & KEKALKAN CGPA CEMERLANG DI UTHM**\n\n"
                    "Secara rasmi, **Anugerah Dekan UTHM** memerlukan **GPA semester sekurang-kurangnya 3.50** "
                    "dengan pendaftaran minimum **12 jam kredit** tanpa sebarang kursus gagal.\n\n"
                    "💡 **Strategi Praktikal Untuk Capai & Kekalkan Pointer Tinggi:**\n"
                    "• 🎯 **Kuasai Markah Kerja Kursus (Carry Marks):** Sasarkan 80% ke atas bagi kuiz, makmal, tugasan, dan projek kerana ia menjadi penyumbang besar sebelum peperiksaan akhir.\n"
                    "• 📅 **Rancang Dari Minggu Pertama:** Semak silibus setiap kursus, tandakan tarikh penting, dan elakkan menangguhkan tugasan hingga saat akhir.\n"
                    "• 🧮 **Simulasi Sasaran Gred:** Gunakan arahan `/calculator` di chatbot ini untuk mengira gred sasaran setiap subjek.\n"
                    "• 👥 **Bincang Kertas Lepas & Rujuk Pensyarah:** Latih diri dengan past year papers dan gunakan masa rundingan pensyarah bila kurang faham.\n"
                    "• ✅ **Jaga Kehadiran Penuh:** Walaupun syarat minimum UTHM ialah 80%, hadir setiap kuliah membantu anda menangkap fokus utama peperiksaan.\n\n"
                    "📌 _Ini adalah panduan akademik umum. Untuk syarat rasmi anugerah, rujuk menu **Awards & Recognition**._"
                )
            return (
                "🏆 **TIPS TO ACHIEVE DEAN'S LIST & MAINTAIN A STRONG CGPA AT UTHM**\n\n"
                "Officially, the **UTHM Dean's List Award** requires a semester **GPA of at least 3.50** "
                "with a minimum of **12 registered credit hours** and no failed courses.\n\n"
                "💡 **Practical Strategies From Semester One:**\n"
                "• 🎯 **Protect Your Carry Marks Early:** Aim for 80%+ in quizzes, labs, and coursework so you enter final exams with a comfortable cushion.\n"
                "• 📅 **Start Strong in Week 1:** Map out every syllabus deadline early and build a weekly revision habit rather than cramming.\n"
                "• 🧮 **Track With the GPA Calculator:** Use `/calculator` in this chatbot to plan the exact grades needed for your target CGPA.\n"
                "• 👥 **Use Past-Year Papers & Lecturer Consultations:** Practice real exam patterns and clarify difficult concepts early.\n"
                "• ✅ **Prioritize High-Credit Courses:** Give extra focus to 3- and 4-credit subjects since they carry the largest impact on your CGPA.\n\n"
                "📌 _This is general academic advice. For official award criteria, check **Awards & Recognition** in the main menu._"
            )

        # Category B: Time Management & Balancing Study + Co-Curricular / Clubs
        if any(k in cleaned_input for k in [
            "urus masa", "pengurusan masa", "time management", "persatuan", "kokurikulum",
            "kelab", "seimbang", "balance"
        ]):
            last_prediction["intent"] = "general_academic_tips"
            last_prediction["confidence"] = 1.0
            language = detect_language(user_input)
            conversation_context["last_intent"] = "general_academic_tips"
            conversation_context["last_language"] = language
            set_ui_choices("after", after_answer_choices(language))
            if language == "bm":
                return (
                    "⏰ **PANDUAN PENGURUSAN MASA ANTARA BELAJAR & AKTIVITI PERSATUAN**\n\n"
                    "Mengimbangi akademik dan aktiviti kampus sangat penting supaya CGPA kekal mantap sambil membina kemahiran insaniah:\n\n"
                    "• 🗓️ **Gunakan Jadual Mingguan (Time Blocking):** Tetapkan blok waktu tetap untuk kuliah, ulang kaji, dan mesyuarat persatuan menggunakan Google Calendar atau Notion.\n"
                    "• 🎯 **Utamakan Tugasan Mengikut Keutamaan:** Selesaikan tugasan akademik berimpak tinggi dan tarikh tutup terdekat dahulu sebelum komitmen luar kuliah.\n"
                    "• 🚦 **Hadkan Bilangan Jawatan Aktif:** Pilih 1 hingga 2 persatuan yang benar-benar relevan dengan kerjaya anda agar tidak keletihan (burnout).\n"
                    "• 🤝 **Agihkan Tugas Secara Berpasukan:** Dalam persatuan, belajar delegasi tugasan dan elakkan memikul semua kerja seorang diri.\n"
                    "• 🛡️ **Lindungi Minggu Peperiksaan:** Maklumkan awal kepada jawatankuasa persatuan untuk memberi fokus penuh kepada ulang kaji 2 minggu sebelum peperiksaan akhir.\n\n"
                    "💡 _Anda juga boleh guna `/countdown` untuk memantau tarikh penting kalendar akademik UTHM._"
                )
            return (
                "⏰ **TIME MANAGEMENT TIPS: BALANCING STUDY & CAMPUS ACTIVITIES**\n\n"
                "Balancing academics with clubs and societies builds strong soft skills without hurting your CGPA:\n\n"
                "• 🗓️ **Use Weekly Time Blocking:** Reserve dedicated blocks for classes, revision, and club meetings in Google Calendar or a planner.\n"
                "• 🎯 **Prioritize Academic Deadlines First:** Complete high-weight coursework and upcoming tests before committing extra hours to events.\n"
                "• 🚦 **Be Selective With Roles:** Focus on 1 to 2 meaningful clubs instead of overcommitting and risking burnout.\n"
                "• 🤝 **Delegate Inside Committees:** Share event responsibilities clearly with teammates instead of carrying everything alone.\n"
                "• 🛡️ **Protect Exam Weeks:** Scale back co-curricular duties at least two weeks before final exams to focus on revision.\n\n"
                "💡 _Use `/countdown` anytime to track key UTHM academic milestones._"
            )

        # Category C: Viva, Presentation, FYP / PSM, Literature Review & Topic Selection
        if any(k in cleaned_input for k in [
            "viva", "pembentangan", "presentation", "psm", "fyp", "projek tahun akhir",
            "final year project", "literature review", "kajian literatur", "tajuk projek", "proposal"
        ]):
            last_prediction["intent"] = "general_academic_tips"
            last_prediction["confidence"] = 1.0
            language = detect_language(user_input)
            conversation_context["last_intent"] = "general_academic_tips"
            conversation_context["last_language"] = language
            set_ui_choices("after", after_answer_choices(language))
            if language == "bm":
                return (
                    "🎤 **PANDUAN PEMBENTANGAN VIVA, PEMILIHAN TAJUK & PENULISAN PSM/FYP**\n\n"
                    "Berikut ialah panduan praktikal untuk membantu anda cemerlang dalam Projek Sarjana Muda (PSM):\n\n"
                    "• 🎯 **Pemilihan Tajuk PSM:** Pilih masalah sebenar yang jelas skopnya, boleh diukur hasil ujiannya, serta selari dengan kepakaran penyelia anda.\n"
                    "• 📚 **Penulisan Literature Review:** Susun kajian lepas mengikut tema atau pendekatan teknologi, bandingkan kekuatan serta kelemahan dalam jadual, dan tunjukkan jurang (research gap) yang diselesaikan projek anda.\n"
                    "• 🖥️ **Slide Pembentangan Viva Ringkas:** Gunakan poin ringkas, rajah seni bina/ERD yang jelas, dan elakkan perenggan panjang pada slide.\n"
                    "• 🧪 **Sediakan Demo & Pelan Sandaran:** Uji sistem secara live sebelum viva dan simpan video rakaman demo sebagai sandaran jika internet terganggu.\n"
                    "• 💬 **Jawab Soalan Panel Dengan Yakin:** Dengar soalan hingga habis, kaitkan jawapan dengan objektif serta keputusan ujian projek anda, dan akui batasan sistem secara jujur sebagai cadangan penambahbaikan masa depan.\n\n"
                    "📌 _Ini adalah panduan akademik umum. Untuk format laporan rasmi fakulti, rujuk garis panduan PSM fakulti anda._"
                )
            return (
                "🎤 **FYP / PSM GUIDE: TOPIC SELECTION, LITERATURE REVIEW & VIVA TIPS**\n\n"
                "Here are practical guidelines to excel in your Final Year Project (FYP / PSM):\n\n"
                "• 🎯 **Choosing a Strong Topic:** Pick a real, well-scoped problem with measurable testing outcomes that aligns with your supervisor's expertise.\n"
                "• 📚 **Writing a Clear Literature Review:** Group prior studies by theme or technique, summarize their pros and limitations in a comparison table, and clearly state the gap your system addresses.\n"
                "• 🖥️ **Keep Viva Slides Clean:** Highlight problem statement, objectives, architecture, and test results using visuals instead of walls of text.\n"
                "• 🧪 **Prepare a Backup Demo:** Test your live system beforehand and keep a short recorded walkthrough ready in case of network issues.\n"
                "• 💬 **Handle Panel Q&A Confidently:** Listen carefully, link your answer back to your objectives and evaluation data, and frame limitations constructively as future work.\n\n"
                "📌 _This is general academic advice. Refer to your faculty PSM handbook for official thesis formatting rules._"
            )

        # Category D: Group Assignment & Teamwork Management
        if any(k in cleaned_input for k in [
            "kerja kumpulan", "group assignment", "group project", "ahli kumpulan",
            "free rider", "teamwork", "tugasan berkumpulan"
        ]):
            last_prediction["intent"] = "general_academic_tips"
            last_prediction["confidence"] = 1.0
            language = detect_language(user_input)
            conversation_context["last_intent"] = "general_academic_tips"
            conversation_context["last_language"] = language
            set_ui_choices("after", after_answer_choices(language))
            if language == "bm":
                return (
                    "🤝 **TIPS MENGURUS KERJA KUMPULAN (GROUP ASSIGNMENT) DENGAN BERKESAN**\n\n"
                    "Kerja berkumpulan yang teratur mengelakkan beban berat di saat akhir:\n\n"
                    "• 📋 **Agih Tugas Bertulis Dari Awal:** Bahagikan bahagian tugasan secara jelas beserta tarikh siap dalaman (2–3 hari sebelum tarikh tutup sebenar).\n"
                    "• 💬 **Gunakan Rekod Komunikasi Jelas:** Pantau kemajuan melalui kumpulan WhatsApp/Telegram atau Google Docs supaya sumbangan setiap ahli dapat dilihat secara telus.\n"
                    "• 🗣️ **Tegur Secara Profesional & Awal:** Jika ada ahli kurang memberi kerjasama, hubungi secara peribadi dengan baik dan berikan tugasan kecil yang spesifik beserta tempoh jelas.\n"
                    "• 👨‍🏫 **Maklumkan Pensyarah Jika Berlarutan:** Sekiranya tiada perubahan selepas peringatan berhemah, simpan bukti pembahagian kerja dan maklumkan pensyarah kursus lebih awal (bukan pada hari penghantaran)."
                )
            return (
                "🤝 **TIPS FOR MANAGING GROUP ASSIGNMENTS & TEAMWORK**\n\n"
                "Clear structure prevents last-minute stress in university group projects:\n\n"
                "• 📋 **Assign Written Tasks Early:** Divide every section clearly with internal deadlines 2 to 3 days before the official submission date.\n"
                "• 💬 **Track Progress Transparently:** Collaborate in shared tools (Google Docs, GitHub, or Telegram) so each member's contribution is visible.\n"
                "• 🗣️ **Address Issues Early & Politely:** If a teammate is unresponsive, message them respectfully with a clear, bite-sized task and deadline.\n"
                "• 👨‍🏫 **Escalate Early When Needed:** If cooperation still fails, keep records of task allocation and inform your lecturer well before submission day."
            )

        # Category E: Exam Anxiety, Open-Book Exam, Note-Taking, Motivation & General Study Tips
        if any(k in cleaned_input for k in [
            "belajar", "study", "exam", "peperiksaan", "final", "gemuruh", "nervous", "gugup",
            "anxiety", "stress", "nota", "note", "open book", "open-book", "motivasi",
            "motivated", "fokus", "focus", "ingat", "ulang kaji", "hafal", "subjek susah", "difficult"
        ]):
            last_prediction["intent"] = "general_academic_tips"
            last_prediction["confidence"] = 1.0
            language = detect_language(user_input)
            conversation_context["last_intent"] = "general_academic_tips"
            conversation_context["last_language"] = language
            set_ui_choices("after", after_answer_choices(language))
            if language == "bm":
                return (
                    "📚 **PANDUAN BELAJAR, NOTA KULIAH & PERSEDIAAN PEPERIKSAAN**\n\n"
                    "Berikut ialah amalan terbukti berkesan untuk membantu anda belajar lebih fokus, mengingat lebih lama, dan kekal tenang semasa peperiksaan:\n\n"
                    "• 📝 **Buat Nota Aktif (Cornell / Peta Minda):** Ringkaskan konsep utama dengan ayat sendiri selepas setiap kuliah dan catat kata kunci penting bagi memudahkan ulang kaji pantas.\n"
                    "• ⏱️ **Belajar Secara Berfasa (Pomodoro):** Fokus 25 hingga 40 minit diikuti rehat 5 minit; pecahkan subjek sukar kepada topik kecil supaya lebih mudah dihadam.\n"
                    "• 📖 **Strategi Open-Book & Final Exam:** Susun indeks nota mengikut bab (sticky tabs), fahami konsep aplikasi (bukan sekadar hafalan), dan latih diri menjawab soalan tahun lepas mengikut masa sebenar.\n"
                    "• 🧘 **Atasi Gemuruh Sebelum Dewan Peperiksaan:** Sediakan slip peperiksaan dan alat tulis malam sebelumnya, tidur cukup sekurang-kurangnya 6 hingga 7 jam, dan tarik nafas perlahan sebelum mula membaca soalan.\n"
                    "• 💡 **Kekalkan Motivasi:** Tetapkan sasaran kecil setiap minggu dan gunakan `/calculator` atau `/countdown` untuk memantau kemajuan semester anda."
                )
            return (
                "📚 **STUDY HABITS, NOTE-TAKING, MOTIVATION & EXAM PREPARATION GUIDE**\n\n"
                "Here are proven strategies to stay motivated, retain concepts better, and perform calmly in exams:\n\n"
                "• 📝 **Take Active Notes (Cornell / Mind Maps):** Summarize lecture concepts in your own words right after class and highlight key formulas or definitions.\n"
                "• ⏱️ **Break Hard Subjects Into Small Wins:** Study in focused 25 to 40-minute blocks with short breaks, tackling one subtopic at a time to stay motivated.\n"
                "• 📖 **Open-Book & Final Exam Prep:** Index your notes by chapter with clear tabs, focus on applying concepts rather than memorizing pages, and practice timed past-year questions.\n"
                "• 🧘 **Manage Exam Nervousness:** Prepare your exam slip and stationery the night before, get proper sleep, and read all instructions calmly before starting.\n"
                "• 💡 **Track Your Progress:** Use `/calculator` to simulate your target GPA or `/countdown` to stay ahead of semester milestones."
            )

    # 4. Study duration
    if any(word in cleaned_input for word in [
        "berapa lama pengajian",
        "tempoh pengajian",
        "berapa tahun belajar",
        "berapa semester",
        "study duration",
        "how long is degree",
        "how long is diploma",
        "how many years",
        "how many semesters",
    ]):
        last_prediction["intent"] = "study_duration"
        last_prediction["confidence"] = 1.0
        return build_response("study_duration", user_input)

    # --- Direct Core Keyword Intent Shortcuts ---
    if any(term in cleaned_input for term in ["first class", "kelas pertama", "second class", "kelas kedua", "degree classification"]):
        last_prediction["intent"] = "degree_classification"
        last_prediction["confidence"] = 1.0
        return build_response("degree_classification", user_input)

    if any(term in cleaned_input for term in ["etika pemakaian", "pakaian", "pemakaian", "dress code", "baju", "attire"]):
        last_prediction["intent"] = "etika_pemakaian"
        last_prediction["confidence"] = 1.0
        return build_response("etika_pemakaian", user_input)

    if any(term in cleaned_input for term in ["dekan", "dean"]):
        last_prediction["intent"] = "deans_award"
        last_prediction["confidence"] = 1.0
        return build_response("deans_award", user_input)

    if any(term in cleaned_input for term in ["diraja", "royal"]):
        last_prediction["intent"] = "anugerah_diraja"
        last_prediction["confidence"] = 1.0
        return build_response("anugerah_diraja", user_input)

    if any(term in cleaned_input for term in ["naib canselor", "vice chancellor", "vice-chancellor"]):
        last_prediction["intent"] = "anugerah_naib_canselor"
        last_prediction["confidence"] = 1.0
        return build_response("anugerah_naib_canselor", user_input)

    if any(term in cleaned_input for term in ["canselor", "chancellor"]):
        last_prediction["intent"] = "anugerah_canselor"
        last_prediction["confidence"] = 1.0
        return build_response("anugerah_canselor", user_input)

    if any(term in cleaned_input for term in ["muet"]):
        last_prediction["intent"] = "ppa_muet_info"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_muet_info", user_input)

    if any(term in cleaned_input for term in [
        "rayuan gred", "semak gred", "rayuan gred subjek", "appeal grade",
        "grade appeal", "review grade", "review exam grade", "grade review",
        "recheck grade", "special exam"
    ]) or (
        any(w in cleaned_input for w in ["appeal", "rayuan", "recheck", "semak semula"])
        and any(w in cleaned_input for w in ["grade", "gred", "exam", "peperiksaan", "markah", "result", "keputusan"])
    ):
        last_prediction["intent"] = "special_exam_appeal"
        last_prediction["confidence"] = 1.0
        return build_response("special_exam_appeal", user_input)

    if any(term in cleaned_input for term in ["surat pengesahan", "verification letter"]):
        last_prediction["intent"] = "ppa_student_verification_letter"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_student_verification_letter", user_input)

    if any(term in cleaned_input for term in ["ptptn"]):
        last_prediction["intent"] = "ppa_ptptn_exemption"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_ptptn_exemption", user_input)

    if any(term in cleaned_input for term in ["hubungi ppa", "contact ppa", "nombor ppa", "pejabat ppa", "telefon ppa"]):
        last_prediction["intent"] = "contact_ppa"
        last_prediction["confidence"] = 1.0
        return build_response("contact_ppa", user_input)

    if any(term in cleaned_input for term in [
        "withdraw course", "withdraw subject", "course withdrawal", "tarik diri kursus", "tarik diri subjek"
    ]) or (
        "withdraw" in cleaned_input
        and any(w in cleaned_input for w in ["course", "subject", "class"])
        and "study" not in cleaned_input
        and "university" not in cleaned_input
    ):
        last_prediction["intent"] = "ppa_course_withdrawal_rules"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_course_withdrawal_rules", user_input)

    if any(term in cleaned_input for term in [
        "defer study", "defer semester", "deferment of study", "deferment",
        "tangguh pengajian", "tangguh semester", "report duty", "lapor diri"
    ]):
        last_prediction["intent"] = "ppa_defer_study_rules"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_defer_study_rules", user_input)

    if any(term in cleaned_input for term in [
        "quit study", "stop study", "withdraw from study", "withdraw from university", "berhenti pengajian"
    ]):
        last_prediction["intent"] = "ppa_quit_study_rules"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_quit_study_rules", user_input)

    if any(term in cleaned_input for term in [
        "exam timetable", "exam schedule", "final exam timetable", "final exam schedule", "jadual peperiksaan"
    ]):
        last_prediction["intent"] = "ppa_final_exam_schedule"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_final_exam_schedule", user_input)

    if any(term in cleaned_input for term in [
        "graduation requirement", "graduation eligibility", "requirement to graduate",
        "how to graduate", "syarat graduasi", "syarat bergraduat"
    ]):
        last_prediction["intent"] = "graduation_eligibility"
        last_prediction["confidence"] = 1.0
        return build_response("graduation_eligibility", user_input)

    if any(term in cleaned_input for term in [
        "minimum credit", "maximum credit", "credit hour", "credit hours", "jam kredit"
    ]):
        last_prediction["intent"] = "course_registration_rules"
        last_prediction["confidence"] = 1.0
        return build_response("course_registration_rules", user_input)

    if any(term in cleaned_input for term in [
        "attendance", "kehadiran", "absent from class", "ponteng"
    ]):
        last_prediction["intent"] = "attendance_rules"
        last_prediction["confidence"] = 1.0
        return build_response("attendance_rules", user_input)

    if any(term in cleaned_input for term in [
        "repeat course", "repeat subject", "repeat a course", "repeat a subject",
        "retake", "failed course", "failed subject", "upgrade grade",
        "ulang kursus", "ulang subjek"
    ]):
        last_prediction["intent"] = "repeat_upgrade_course"
        last_prediction["confidence"] = 1.0
        return build_response("repeat_upgrade_course", user_input)

    if any(term in cleaned_input for term in [
        "academic standing", "academic status", "status akademik", "kedudukan baik",
        "kedudukan bersyarat", "kena buang", "gagal dan diberhentikan", "dismissed"
    ]) or (
        any(w in cleaned_input for w in ["cgpa", "gpa", "cpa"])
        and any(w in cleaned_input for w in ["bawah 2", "below 2", "kurang 2", "under 2", "probation", "gagal"])
    ):
        last_prediction["intent"] = "academic_status"
        last_prediction["confidence"] = 1.0
        return build_response("academic_status", user_input)

    if any(term in cleaned_input for term in [
        "update student information", "update student info", "update personal info",
        "kemaskini maklumat pelajar", "pengemaskinian maklumat pelajar"
    ]):
        last_prediction["intent"] = "ppa_online_applications"
        last_prediction["confidence"] = 1.0
        return build_response("ppa_online_applications", user_input)

    # --- STAGE 1: Dataset Exact / High Similarity Match ---
    matched_row, match_score = find_dataset_match(cleaned_input)

    if matched_row is not None:
        last_prediction["intent"] = matched_row["intent"]
        last_prediction["confidence"] = match_score
        return build_response_from_row(matched_row, user_input)

    # --- STAGE 1.5: Deterministic Shortcut Rules (before fuzzy vector search) ---
    if cleaned_input in ["daftar kursus", "daftar subjek", "pendaftaran kursus", "register course", "course registration"]:
        last_prediction["intent"] = "course_registration"
        last_prediction["confidence"] = 1.0
        return build_response("course_registration", user_input)

    if cleaned_input in ["gugur subjek", "gugur kursus", "tambah kursus", "tambah subjek", "add course", "drop course"]:
        last_prediction["intent"] = "add_drop_course"
        last_prediction["confidence"] = 1.0
        return build_response("add_drop_course", user_input)

    if cleaned_input in ["peperiksaan akhir", "jadual peperiksaan", "exam timetable", "final exam", "final examination"]:
        last_prediction["intent"] = "final_exam"
        last_prediction["confidence"] = 1.0
        return build_response("final_exam", user_input)

    if cleaned_input in ["graduation", "graduate", "convocation", "konvokesyen"]:
        last_prediction["intent"] = "graduation"
        last_prediction["confidence"] = 1.0
        return build_response("graduation", user_input)

    if cleaned_input in ["academic regulation", "peraturan akademik", "academic rules"]:
        last_prediction["intent"] = "academic_regulation"
        last_prediction["confidence"] = 1.0
        return build_response("academic_regulation", user_input)

    if cleaned_input in ["yuran", "bayar yuran", "fee payment", "tuition fee"]:
        last_prediction["intent"] = "fee_payment"
        last_prediction["confidence"] = 1.0
        return build_response("fee_payment", user_input)

    if any(phrase in cleaned_input for phrase in [
        "yuran pengajian",
        "berapa yuran",
        "semak yuran",
        "tuition fee",
        "fee amount",
        "study fee"
    ]):
        last_prediction["intent"] = "fee_payment"
        last_prediction["confidence"] = 1.0
        return build_response("fee_payment", user_input)

    if cleaned_input in ["ppa contact", "contact ppa", "hubungi ppa", "ppa"]:
        last_prediction["intent"] = "contact_ppa"
        last_prediction["confidence"] = 1.0
        return build_response("contact_ppa", user_input)

    # --- STAGE 2: Gemini Generative AI RAG Engine ---
    gemini_answer = query_gemini(user_input, conversation_context)
    if gemini_answer:
        last_prediction["intent"] = "gemini_llm_rag"
        last_prediction["confidence"] = 0.99
        conversation_context["last_intent"] = "gemini_llm_rag"
        language = detect_language(user_input)
        conversation_context["last_language"] = language
        set_ui_choices("after", after_answer_choices(language))
        return gemini_answer

    # --- STAGE 2B: Vector RAG Semantic Engine Search (strict similarity to prevent wrong guesses) ---
    try:
        semantic_results = semantic_engine.search(cleaned_input, top_k=1, min_similarity=0.48)
        if semantic_results:
            best_semantic = semantic_results[0]
            matched_intent = best_semantic.get("intent")
            if matched_intent:
                intent_rows = df[df["intent"] == matched_intent]
                if not intent_rows.empty:
                    last_prediction["intent"] = matched_intent
                    last_prediction["confidence"] = best_semantic.get("similarity_score", 0.70)
                    return build_response_from_row(intent_rows.iloc[0], user_input)
    except Exception:
        pass

    ppa_title_shortcuts = {
        "ppa_class_schedule": [
            "jadual waktu kuliah akademik",
            "jadual kuliah akademik",
            "academic class schedule",
            "class schedule"
        ],
        "ppa_student_work_schedule": [
            "jadual kerja pelajar",
            "student work schedule"
        ],
        "ppa_muet_info": [
            "kalendar muet",
            "muet calendar",
            "muet information",
            "maklumat muet"
        ],
        "ppa_graduate_list": [
            "senarai graduan uthm",
            "graduate list",
            "list of uthm graduates"
        ],
        "ppa_ptptn_exemption": [
            "pengecualian ptptn",
            "ptptn exemption"
        ],
        "ppa_shared_lecture_room": [
            "ruang kuliah gunasama",
            "ruang guna sama",
            "shared lecture room"
        ],
        "ppa_online_applications": [
            "aplikasi online",
            "aplikasi atas talian",
            "online applications"
        ]
    }

    for intent, phrases in ppa_title_shortcuts.items():
        if cleaned_input in phrases:
            last_prediction["intent"] = intent
            last_prediction["confidence"] = 1.0
            return build_response(intent, user_input)

    # 7. Context follow-up
    last_intent = conversation_context.get("last_intent")

    if cleaned_input in yes_words and last_intent == "document_request":
        last_document = conversation_context.get("last_document")
        language = conversation_context.get("last_language", detect_language(user_input))

        conversation_context["last_intent"] = None
        conversation_context["last_document"] = None
        conversation_context["last_document_file"] = None

        if language == "bm":
            display_name = get_document_display_name(last_document, language)
            return (
                f"Ini ringkasan ringkas untuk {display_name}:\n\n"
                f"{get_document_detail(last_document, language)}\n\n"
                "Anda boleh taip soalan akademik seterusnya."
            )

        return (
            f"Here is a short summary of {last_document}:\n\n"
            f"{get_document_detail(last_document, language)}\n\n"
            "Please type your next academic question."
        )

    if cleaned_input in yes_words or cleaned_input.isdigit() or is_academic_like(cleaned_input):
        context_response = handle_context_follow_up(cleaned_input, last_intent, user_input)
        if context_response:
            return context_response

    if cleaned_input in yes_words:
        language = conversation_context.get("last_language", detect_language(user_input))
        if language == "bm":
            return "Baik. Sila taip soalan akademik seterusnya."

        return "Sure. Please type your next academic question."

    # 9. AI model prediction
    confidence = 0.0
    try:
        predicted_intent = model.predict([cleaned_input])[0]
        confidence = max(model.predict_proba([cleaned_input])[0])

        print("DEBUG Intent:", predicted_intent)
        print("DEBUG Confidence:", round(confidence, 2))
        print("LAST INTENT:", last_intent)

        if confidence >= MODEL_CONFIDENCE_THRESHOLD:
            last_prediction["intent"] = predicted_intent
            last_prediction["confidence"] = confidence
            return build_response(predicted_intent, user_input)
    except Exception:
        pass

    # 10. Official Web Source Fallback (Only if Dataset, Vector Search, and ML Model fail)
    official_source_response = search_official_web_source(user_input)
    if official_source_response:
        last_prediction["intent"] = "official_web_source"
        last_prediction["confidence"] = 1.0
        return official_source_response

    last_prediction["intent"] = None
    last_prediction["confidence"] = confidence

    suggestions = find_dataset_suggestions(cleaned_input)
    if suggestions and (is_academic_like(cleaned_input) or max(score_dataset_question(cleaned_input, row["clean_question"]) for row in suggestions) >= 0.70):
        return build_suggestion_response(suggestions, user_input)

    # 11. Domain-Aware Safe Unanswered Fallback (helpful general guidance without fabricating facts)
    language = detect_language(user_input)
    set_ui_choices("after", after_answer_choices(language))

    is_fee_finance = any(w in cleaned_input for w in [
        "yuran", "penangguhan", "tangguh bayar", "ansuran", "denda", "bayaran",
        "bendahari", "fee", "fees", "deferment", "installment", "fine", "payment", "refund"
    ])
    is_scholarship = any(w in cleaned_input for w in [
        "biasiswa", "scholarship", "bantuan", "zakat", "dermasiswa", "pinjaman", "hepa", "jpa", "mara"
    ])
    is_facility = any(w in cleaned_input for w in [
        "kolej", "asrama", "hostel", "bilik", "loker", "locker", "perpustakaan", "ptta", "library", "parking", "bas"
    ])

    if language == "bm":
        if is_fee_finance:
            return (
                "ℹ️ **MAKLUMAT SPESIFIK BELUM DIREKODKAN (YURAN & KEWANGAN)**\n\n"
                "Maaf, maklumat rasmi yang tepat seperti tarikh akhir, kadar khusus, atau syarat terkini bagi soalan anda "
                "belum terdapat dalam pangkalan pengetahuan chatbot buat masa ini, jadi saya tidak dapat memberikan tarikh "
                "atau angka khusus bagi mengelakkan maklumat yang salah.\n\n"
                "💡 **Panduan Umum & Langkah Disyorkan:**\n"
                "• 🏛️ Urusan berkaitan penangguhan yuran, ansuran, atau pelarasan kewangan lazimnya diuruskan oleh "
                "**Pejabat Bendahari UTHM** dengan penyelarasan **Pejabat Pengurusan Akademik (PPA)** sebelum tempoh pendaftaran/peperiksaan.\n"
                "• 🌐 Sila semak pengumuman rasmi terkini di **SMAP Online** (https://smap.uthm.edu.my/) dan portal "
                "**Pejabat Bendahari UTHM** (https://bendahari.uthm.edu.my/).\n"
                "• 📄 Sediakan **nombor matrik**, penyata yuran, serta dokumen sokongan berkaitan sebelum membuat pertanyaan atau permohonan rasmi.\n"
                "• 🔗 Anda juga boleh merujuk portal rasmi PPA di https://amo.uthm.edu.my/ atau menu **Tuition Fees** untuk jadual yuran asas."
            )
        if is_scholarship:
            return (
                "ℹ️ **MAKLUMAT SPESIFIK BELUM DIREKODKAN (BIASISWA & BANTUAN KEWANGAN)**\n\n"
                "Maaf, tarikh tutup rasmi atau syarat khusus bagi biasiswa atau bantuan kewangan tersebut belum direkodkan "
                "dalam pangkalan pengetahuan chatbot, jadi saya tidak dapat mengesahkan tarikh tepat buat masa ini.\n\n"
                "💡 **Panduan Umum & Langkah Disyorkan:**\n"
                "• 🏛️ Permohonan biasiswa dalaman, zakat, atau bantuan kebajikan pelajar lazimnya dihebahkan melalui "
                "**Pejabat Hal Ehwal Pelajar (HEPA)**, fakulti masing-masing, dan hebahan rasmi **SMAP Online** (https://smap.uthm.edu.my/).\n"
                "• 🌐 Sila semak pengumuman terkini di laman rasmi UTHM (https://www.uthm.edu.my/) atau hubungi pejabat fakulti anda.\n"
                "• 📄 Sebagai persediaan awal, biasanya dokumen seperti salinan keputusan peperiksaan, pengesahan pelajar, dan penyata pendapatan diperlukan."
            )
        if is_facility:
            return (
                "ℹ️ **MAKLUMAT SPESIFIK BELUM DIREKODKAN (KEMUDAHAN KAMPUS)**\n\n"
                "Maaf, soalan anda melibatkan perkhidmatan atau kemudahan kampus yang tidak berada secara langsung dalam "
                "pangkalan data peraturan akademik PPA chatbot ini.\n\n"
                "💡 **Panduan Umum & Langkah Disyorkan:**\n"
                "• 🏛️ Bagi urusan kolej kediaman atau asrama, sila rujuk **Pusat Perumahan Pelajar (PRP) / pejabat kolej kediaman** anda.\n"
                "• 📚 Bagi urusan loker, peminjaman buku, atau fasiliti perpustakaan, sila rujuk **Perpustakaan Tunku Tun Aminah (PTTA)**.\n"
                "• 🌐 Anda juga boleh menyemak direktori rasmi perkhidmatan pelajar melalui portal UTHM di https://www.uthm.edu.my/."
            )
        return (
            "ℹ️ **MAKLUMAT SPESIFIK BELUM DIREKODKAN**\n\n"
            "Maaf, saya belum mempunyai maklumat rasmi yang spesifik dan disahkan untuk menjawab soalan ini secara tepat "
            "tanpa risiko memberikan jawapan yang salah.\n\n"
            "💡 **Panduan Umum & Langkah Disyorkan:**\n"
            "• 🌐 Semak hebahan dan status terkini di **SMAP Online** (https://smap.uthm.edu.my/) atau portal rasmi **PPA UTHM** (https://amo.uthm.edu.my/).\n"
            "• 👨‍🏫 Anda juga boleh merujuk **Penasihat Akademik (PA)** atau pejabat fakulti bagi pengesahan kes khusus.\n"
            "• 📌 Buat masa ini, saya boleh membantu terus mengenai **GPA/CGPA, pendaftaran kursus, tambah/gugur kursus, peperiksaan akhir, yuran pengajian, graduasi, pindah kredit, dan 88 dokumen rasmi PPA**."
        )

    if is_fee_finance:
        return (
            "ℹ️ **SPECIFIC OFFICIAL DETAIL NOT YET RECORDED (FEES & FINANCE)**\n\n"
            "Sorry, the exact official deadline, specific charge, or current policy detail for your enquiry is not yet "
            "stored in the chatbot's verified knowledge base, so I cannot state a specific date or figure to avoid giving inaccurate information.\n\n"
            "💡 **General Guidance & Recommended Steps:**\n"
            "• 🏛️ Matters involving fee deferment, installment plans, or financial adjustments are typically handled by the "
            "**UTHM Bursary Office (Pejabat Bendahari)** in coordination with **PPA** ahead of registration or final examination periods.\n"
            "• 🌐 Please check the latest official announcements on **SMAP Online** (https://smap.uthm.edu.my/) and the "
            "**UTHM Bursary Portal** (https://bendahari.uthm.edu.my/).\n"
            "• 📄 Keep your **matric number**, fee statement, and supporting documents ready when contacting the office.\n"
            "• 🔗 You may also check the official PPA portal at https://amo.uthm.edu.my/ or the **Tuition Fees** menu for standard fee schedules."
        )
    if is_scholarship:
        return (
            "ℹ️ **SPECIFIC OFFICIAL DETAIL NOT YET RECORDED (SCHOLARSHIPS & FINANCIAL AID)**\n\n"
            "Sorry, the exact closing date or specific eligibility criteria for that scholarship or financial aid programme "
            "is not yet in the chatbot's verified dataset, so I cannot confirm an exact deadline.\n\n"
            "💡 **General Guidance & Recommended Steps:**\n"
            "• 🏛️ Internal scholarships, zakat, and student welfare aid are normally announced through **Student Affairs (HEPA)**, "
            "your faculty office, and **SMAP Online** (https://smap.uthm.edu.my/).\n"
            "• 🌐 Please check official notices at https://www.uthm.edu.my/ or consult your faculty administrative counter.\n"
            "• 📄 As general preparation, applicants typically need academic transcripts, verification letters, and household income documents."
        )
    if is_facility:
        return (
            "ℹ️ **SPECIFIC OFFICIAL DETAIL NOT YET RECORDED (CAMPUS FACILITIES)**\n\n"
            "Sorry, your question relates to campus housing or facility services outside the PPA academic regulations stored in this chatbot.\n\n"
            "💡 **General Guidance & Recommended Steps:**\n"
            "• 🏛️ For hostel or room-change requests, please contact your **Residential College Office / Student Housing Centre (PRP)**.\n"
            "• 📚 For lockers or library services, please refer to **Perpustakaan Tunku Tun Aminah (PTTA)**.\n"
            "• 🌐 You can also find official campus service directories on the UTHM website at https://www.uthm.edu.my/."
        )
    return (
        "ℹ️ **SPECIFIC OFFICIAL DETAIL NOT YET RECORDED**\n\n"
        "Sorry, I do not yet have verified official information to answer this specific question accurately without risking an incorrect reply.\n\n"
        "💡 **General Guidance & Recommended Steps:**\n"
        "• 🌐 Check the latest announcements on **SMAP Online** (https://smap.uthm.edu.my/) or the official **UTHM PPA Portal** (https://amo.uthm.edu.my/).\n"
        "• 👨‍🏫 You may also consult your **Academic Advisor (PA)** or faculty office for case-specific confirmation.\n"
        "• 📌 Meanwhile, I can answer immediately on **GPA/CGPA, course registration, add/drop, final exams, tuition fees, graduation, credit transfer, and 88 official PPA PDF documents**."
    )
