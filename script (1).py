from flask import Flask, render_template, request, jsonify
import math
import json

app = Flask(__name__)

# --- Constants & Configuration (from MCO 2 Spec) ---
WEIGHTS = {
    "quiz": 0.30,
    "activity": 0.20,
    "midterm": 0.20,
    "final": 0.30
}
PASSING_GRADE = 75.00
RANGES = [
    (97.00, "1.00"), (94.00, "1.25"), (91.00, "1.50"), (88.00, "1.75"),
    (85.00, "2.00"), (82.00, "2.25"), (79.00, "2.50"), (76.00, "2.75"),
    (75.00, "3.00")
]

# --- In-Memory Data Store ---
# This list will hold all student records. It resets when the server restarts.
class_record = []

# --- Helper Functions (Pure Logic) ---

def round_two(value):
    """Rounds a float to 2 decimal places."""
    return round(value + 1e-9, 2) # Added epsilon to handle floating point precision

def parse_score_list(text, field_name):
    """Validates comma-separated scores."""
    scores = []
    errors = []
    
    if not text or text.strip() == "":
        errors.append(f"{field_name}: At least one score is required.")
        return scores, errors

    # Split by comma and clean up whitespace
    tokens = text.split(',')
    for token in tokens:
        token = token.strip()
        if not token:
            continue # Ignore empty tokens like "80,, 90"
            
        try:
            val = float(token)
            if 0 <= val <= 100:
                scores.append(val)
            else:
                errors.append(f"{field_name}: Score '{val}' must be between 0 and 100.")
        except ValueError:
            errors.append(f"{field_name}: '{token}' is not a valid number.")
            
    if len(scores) == 0:
        errors.append(f"{field_name}: No valid scores found.")

    return scores, errors

def parse_single_score(text, field_name):
    """Validates a single midterm/final score."""
    errors = []
    val = None
    
    if not text or text.strip() == "":
        errors.append(f"{field_name} is required.")
        return None, errors

    try:
        val = float(text.strip())
        if not (0 <= val <= 100):
            errors.append(f"{field_name} must be between 0 and 100.")
            val = None
    except ValueError:
        errors.append(f"{field_name} must be a valid number.")
        val = None
        
    return val, errors

def calculate_equivalent(grade_pct):
    """Determines the 1.00–5.00 equivalent using If/Else-if ladder."""
    for threshold, equivalent in RANGES:
        if grade_pct >= threshold:
            return equivalent
    return "5.00" # Below 75

def calculate_remark(equivalent, grade_pct):
    """Determines Passed/Failed remark using switch/case logic."""
    # Python 3.10+ uses match/case
    match equivalent:
        case "1.00" | "1.25": return "Passed (Excellent)"
        case "1.50" | "1.75": return "Passed (Very Good)"
        case "2.00" | "2.25": return "Passed (Good)"
        case "3.00":          return "Passed"
        case _:
            return "Passed" if grade_pct >= PASSING_GRADE else "Failed"

def process_student_data(data):
    """Core calculation engine combining all MCO 2 processes."""
    errors = []

    # 1. Validate Name
    name = data.get('studentName', '').strip()
    if not name:
        errors.append("Student Name is required.")
    else:
        # Check for duplicates
        for student in class_record:
            if student['name'].lower() == name.lower():
                errors.append(f"Student name '{name}' already exists in the record.")
                break

    # 2. Parse & Validate Scores (Iteration + Selection)
    raw_quizzes = data.get('quizScores', '')
    raw_acts = data.get('activityScores', '')
    midterm_str = data.get('midtermExam', '')
    final_str = data.get('finalExam', '')
    drop_lowest = data.get('dropLowest') == 'on'

    quizzes, q_errors = parse_score_list(raw_quizzes, "Quiz Scores")
    activities, a_errors = parse_score_list(raw_acts, "Activity Scores")
    midterm, m_errors = parse_single_score(midterm_str, "Midterm Exam")
    final, f_errors = parse_single_score(final_str, "Final Exam")

    errors.extend(q_errors)
    errors.extend(a_errors)
    errors.extend(m_errors)
    errors.extend(f_errors)

    # If validation fails, return errors early
    if errors:
        return False, errors

    # 3. Logic processing (Drop lowest, Averages, Weighted Grade)

    # Drop lowest quiz (copy array, sort, slice from index 1)
    working_quizzes = list(quizzes)
    dropped_quiz = None
    if drop_lowest and len(working_quizzes) >= 2:
        working_quizzes.sort()
        dropped_quiz = working_quizzes[0]
        working_quizzes = working_quizzes[1:] 

    # Accumulator loops for averages
    quiz_sum = 0
    for q in working_quizzes: quiz_sum += q
    quiz_avg = quiz_sum / len(working_quizzes)

    act_sum = 0
    for a in activities: act_sum += a
    act_avg = act_sum / len(activities)

    # Compute weighted grade (rounded to 2 decimals)
    raw_grade_pct = (quiz_avg * WEIGHTS['quiz']) + \
                    (act_avg * WEIGHTS['activity']) + \
                    (midterm * WEIGHTS['midterm']) + \
                    (final * WEIGHTS['final'])
    
    final_grade_pct = round_two(raw_grade_pct)

    # Grading Scale & Remarks
    equivalent = calculate_equivalent(final_grade_pct)
    remark = calculate_remark(equivalent, final_grade_pct)

    # 4. Construct Student Record Object
    student_record = {
        "name": name,
        "quiz_avg": round_two(quiz_avg),
        "act_avg": round_two(act_avg),
        "midterm": midterm,
        "final": final,
        "grade": final_grade_pct,
        "equivalent": equivalent,
        "remark": remark,
        "dropped_quiz": dropped_quiz # Optional info for UI display
    }

    return True, student_record

def perform_ranking_and_stats(records):
    """Sorts records and computes class statistics."""
    if not records:
        return [], {
            "count": 0, "mean": 0, "highest": 0, "lowest": 0, "passed": 0, "failed": 0
        }

    # 5. Rank students highest to lowest (Do...While Bubble Sort implemented in Python)
    n = len(records)
    sorted_records = list(records)
    
    # Do-while loop simulation
    while True:
        swapped = False
        for i in range(0, n - 1):
            # Compare descending (highest first)
            if sorted_records[i]['grade'] < sorted_records[i+1]['grade']:
                # Swap
                sorted_records[i], sorted_records[i+1] = sorted_records[i+1], sorted_records[i]
                swapped = True
        n = n - 1
        if not swapped or n == 1:
            break

    # Assign rank numbers (1 to N)
    for i in range(len(sorted_records)):
        sorted_records[i]['rank'] = i + 1

    # 6. Compute Class Statistics (For Loop)
    total_grade = 0
    highest = sorted_records[0]['grade']
    lowest = sorted_records[0]['grade']
    passed_count = 0
    failed_count = 0

    for rec in sorted_records:
        g = rec['grade']
        total_grade += g
        if g > highest: highest = g
        if g < lowest: lowest = g
        if g >= PASSING_GRADE: passed_count += 1
        else: failed_count += 1

    class_mean = round_two(total_grade / len(sorted_records))

    class_stats = {
        "count": len(sorted_records),
        "mean": class_mean,
        "highest": highest,
        "lowest": lowest,
        "passed": passed_count,
        "failed": failed_count
    }

    return sorted_records, class_stats

# --- Flask Routes (Web Interface) ---

@app.route('/', methods=['GET', 'POST'])
def index():
    """
    Handles GET request to load the page and POST request to add a student.
    """
    if request.method == 'POST':
        # Get form data as a dictionary
        form_data = request.form
        
        success, result_data = process_student_data(form_data)

        if not success:
            # Return validation errors as JSON to be handled by JavaScript
            return jsonify({"status": "error", "messages": result_data}), 400
        else:
            # Add valid student to main record
            class_record.append(result_data)
            # Recalculate everything
            ranked_records, stats = perform_ranking_and_stats(class_record)
            # Return new data as JSON to update UI
            return jsonify({
                "status": "success",
                "messages": ["Student added successfully."],
                "student": result_data,
                "ranked_table_html": render_template('_table_rows.html', students=ranked_records),
                "stats_html": render_template('_stats_panel.html', stats=stats)
            })

    # Initial GET request load
    ranked_records, stats = perform_ranking_and_stats(class_record)
    return render_template('index.html', students=ranked_records, stats=stats)

@app.route('/clear_records', methods=['POST'])
def clear_records():
    """Clears in-memory data store."""
    class_record.clear()
    return jsonify({"status": "success"})


if __name__ == '__main__':
    # Run the Flask app
    app.run(debug=True, port=5000)