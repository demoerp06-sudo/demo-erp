def evaluate_omr_submission(req):
    roll = req.get('studentRollNumber') or 'N/A'
    name = req.get('studentName') or 'Anonymous Student'
    set_code = req.get('setCode') or 'P'
    student = req.get('studentAnswers') or {}
    master = req.get('masterAnswerKey') or {}
    mpq = req.get('marksPerQuestion') if req.get('marksPerQuestion') is not None else 1
    neg = req.get('negativeMarks') if req.get('negativeMarks') is not None else 0
    total = len(master)
    correct_n = wrong_n = un_n = 0
    details = []
    for q in range(1, total + 1):
        correct = str(master.get(str(q)) or master.get(q) or '').upper().strip()
        raw = student.get(str(q)) or student.get(q)
        ans = str(raw).upper().strip() if raw else None
        if not ans:
            un_n += 1
            details.append({'qNumber': q, 'studentAnswer': None, 'correctAnswer': correct, 'status': 'UNATTEMPTED', 'marksAwarded': 0})
        elif ans == correct:
            correct_n += 1
            details.append({'qNumber': q, 'studentAnswer': ans, 'correctAnswer': correct, 'status': 'CORRECT', 'marksAwarded': mpq})
        else:
            wrong_n += 1
            details.append({'qNumber': q, 'studentAnswer': ans, 'correctAnswer': correct, 'status': 'WRONG', 'marksAwarded': -neg})
    pos = correct_n * mpq
    ded = wrong_n * neg
    net = max(0, pos - ded)
    mx = total * mpq
    return {'studentRollNumber': roll, 'studentName': name, 'setCode': set_code, 'totalQuestions': total,
            'attempted': correct_n + wrong_n, 'correctCount': correct_n, 'wrongCount': wrong_n, 'unattemptedCount': un_n,
            'positiveMarks': pos, 'negativeMarks': ded, 'netScore': net, 'maxScore': mx,
            'percentage': round(net / mx * 100, 2) if mx > 0 else 0, 'questionDetails': details}
