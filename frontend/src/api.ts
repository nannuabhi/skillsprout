// Use whatever host the page was loaded from (localhost, or a LAN IP when
// opened from a phone) so the API call lands on the same machine as the page.
export const API_BASE = `http://${window.location.hostname}:8010`;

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
  round: number;
  daily_set_id: number;
  grade: number;
  subjects: string[];
  topics: string[] | null;
  questions: Question[];
}

export interface Rounds {
  date: string;
  rounds: number[];
}

export interface PendingSet {
  date: string;
  round: number;
}

export interface PendingResponse {
  pending: PendingSet[];
}

export interface GradeResult {
  number: number;
  subject: string;
  topic: string;
  question: string;
  student_answer: string | null;
  correct_answer: string;
  correct_answer_text: string;
  correct: boolean;
}

export interface GradeResponse {
  date: string;
  round: number;
  score: string;
  results: GradeResult[];
}

export interface AnswerKeyQuestion {
  number: number;
  subject: string;
  topic: string;
  question: string;
  choices: Record<string, string>;
  answer: string;
  answer_text: string;
}

export interface AnswerKey {
  date: string;
  round: number;
  grade: number;
  subjects: string[];
  topics: string[] | null;
  questions: AnswerKeyQuestion[];
}

export interface Settings {
  grade_level: number;
  subjects: string[];
  topics: string[] | null;
}

// Every known topic, grouped by subject, e.g. {"math": ["fractions", ...], ...}
export type TopicsBySubject = Record<string, string[]>;

export interface PerformanceRow {
  date: string;
  topic: string;
  correct: number;
  total: number;
}
