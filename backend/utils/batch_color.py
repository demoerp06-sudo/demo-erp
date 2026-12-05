"""Port of utils/batchColor.ts - must match client/src/utils/batchColor.ts exactly."""
PALETTE = ['#2563eb', '#dc2626', '#16a34a', '#d97706', '#7c3aed', '#0891b2', '#db2777', '#65a30d', '#ea580c',
           '#4f46e5', '#059669', '#c026d3', '#0d9488', '#b45309', '#4338ca', '#be123c', '#0369a1', '#15803d']


def get_batch_color(key):
    if not key:
        return '#64748b'
    h = 0
    for ch in key:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return PALETTE[h % len(PALETTE)]


def batch_key(class_id, section_id):
    return f'{class_id or ""}_{section_id or ""}'
