"""Mount every router at the same prefixes as server/src/index.ts (order matters, like Express)."""
from .http import mount
from apps import (auth, branches, audit, branding, calendar, counselling, discipline, floor_issues,
                  grievances, announcements, batches, classes, notifications, students, attendance, evening_study, lectures, staff, tests)  # noqa

mount('/auth', auth.router)
mount('/branches', branches.router)
mount('/batches', batches.router)
mount('/audit', audit.router)
mount('/announcements', announcements.router)
mount('/calendar', calendar.router)
mount('/counselling', counselling.router)
mount('/discipline', discipline.router)
mount('/floor-issues', floor_issues.router)
mount('/grievances', grievances.router)
mount('/branding', branding.router)
mount('/classes', classes.router)
mount('/notifications', notifications.router)
mount('/students', students.router)
mount('/attendance', attendance.router)
mount('/evening-study', evening_study.router)
mount('/lectures', lectures.router)
mount('/staff', staff.router)
mount('/tests', tests.router)
