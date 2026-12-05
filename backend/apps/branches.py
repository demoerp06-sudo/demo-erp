from core.http import Router, HttpError
from core.db import query, query_one
from core.auth import authenticate

router = Router()


@router.get('/')
def list_branches(req):
    return {'branches': query('SELECT * FROM branches ORDER BY name ASC')}


@router.get('/:branchId/meta', authenticate)
def meta(req):
    bid = req.params['branchId']
    branch = query_one('SELECT * FROM branches WHERE id = $1', [bid])
    if not branch:
        raise HttpError(404, 'Branch not found')
    return {
        'branch': branch,
        'classes': query('SELECT * FROM classes WHERE branch_id = $1', [bid]),
        'sections': query("""SELECT s.*, c.name as class_name FROM sections s
                             JOIN classes c ON s.class_id = c.id WHERE c.branch_id = $1""", [bid]),
        'batches': query('SELECT * FROM batches WHERE branch_id = $1', [bid]),
        'departments': query('SELECT * FROM departments WHERE branch_id = $1', [bid]),
        'subjects': query("""SELECT s.*, d.name as department_name, d.code as department_code
                             FROM subjects s JOIN departments d ON s.department_id = d.id
                             WHERE d.branch_id = $1""", [bid]),
        'rooms': query('SELECT * FROM rooms WHERE branch_id = $1 ORDER BY floor ASC, room_number ASC', [bid]),
    }
