export const API_BASE = "http://127.0.0.1:8010";

export interface Question {
  number: number;
  id: number;
  subject: string;
  topic: string;
  question: string;
  choices: Record<string, string>;
}

export interface DailySet {
  date: string;
  daily_set_id: number;
  questions: Question[];
}

export interface GradeResult {
  number: number;
  subject: string;
  topic: string;
  student_answer: string | null;
  correct: boolean;
}

export interface GradeResponse {
  date: string;
  score: string;
  results: GradeResult[];
}

export interface PerformanceRow {
  date: string;
  topic: string;
  correct: number;
  total: number;
}
