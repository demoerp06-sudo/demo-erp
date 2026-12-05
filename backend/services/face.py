from core.db import query, query_one


def process_classroom_photo(lecture_session_id, _photo_path=''):
    lec = query_one('SELECT class_id, section_id, batch_id FROM lecture_sessions WHERE id = ?', [lecture_session_id])
    if not lec:
        raise Exception('Lecture session not found.')
    students = query("""SELECT id, name, register_number, photo_url FROM student_profiles
                        WHERE class_id = ? AND section_id = ? AND batch_id = ? ORDER BY name ASC""",
                     [lec['class_id'], lec['section_id'], lec['batch_id']])
    results = [{'studentId': s['id'], 'studentName': s['name'], 'registerNumber': s['register_number'],
                'photoUrl': s['photo_url'], 'suggestedStatus': 'PRESENT', 'confidence': 1, 'matchStatus': 'UNCERTAIN',
                'boundingBox': {'x': (i * 110) % 600 + 40, 'y': (i // 5) * 120 + 60, 'width': 80, 'height': 90}}
               for i, s in enumerate(students)]
    return {'detectedCount': 0, 'unknownCount': 0, 'results': results}
