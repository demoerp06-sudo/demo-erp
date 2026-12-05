import { query, queryOne } from '../database/pgDb';

export interface DetectionResult {
  studentId: string;
  studentName: string;
  registerNumber: string;
  photoUrl?: string;
  suggestedStatus: 'PRESENT' | 'ABSENT' | 'LATE' | 'EXCUSED' | 'MEDICAL' | 'ON_LEAVE';
  confidence: number;
  matchStatus: 'CONFIRMED' | 'UNCERTAIN' | 'NOT_DETECTED' | 'UNKNOWN';
  boundingBox?: { x: number; y: number; width: number; height: number };
}

export const faceDetectionService = {
  /**
   * Look up enrolled students for the lecture session and prepare verification entries.
   */
  async processClassroomPhoto(
    lectureSessionId: string,
    _photoPath: string
  ): Promise<{ detectedCount: number; unknownCount: number; results: DetectionResult[] }> {
    const lecture = await queryOne<{ class_id: string; section_id: string; batch_id: string }>(`
      SELECT class_id, section_id, batch_id FROM lecture_sessions WHERE id = ?
    `, [lectureSessionId]);

    if (!lecture) {
      throw new Error('Lecture session not found.');
    }

    const students = await query<{
      id: string;
      name: string;
      register_number: string;
      photo_url?: string;
    }>(`
      SELECT id, name, register_number, photo_url 
      FROM student_profiles 
      WHERE class_id = ? AND section_id = ? AND batch_id = ?
      ORDER BY name ASC
    `, [lecture.class_id, lecture.section_id, lecture.batch_id]);

    const results: DetectionResult[] = students.map((student, idx) => ({
      studentId: student.id,
      studentName: student.name,
      registerNumber: student.register_number,
      photoUrl: student.photo_url,
      suggestedStatus: 'PRESENT',
      confidence: 1,
      matchStatus: 'UNCERTAIN',
      boundingBox: {
        x: (idx * 110) % 600 + 40,
        y: Math.floor(idx / 5) * 120 + 60,
        width: 80,
        height: 90
      }
    }));

    return {
      detectedCount: 0,
      unknownCount: 0,
      results
    };
  }
};
