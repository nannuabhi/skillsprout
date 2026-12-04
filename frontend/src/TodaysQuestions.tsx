import { useEffect, useRef, useState } from "react";
import { API_BASE } from "./api";
import type { DailySet } from "./api";
import { DAILY_SET_CHANGED_EVENT } from "./SettingsBar";
import RoundTabs from "./RoundTabs";

const SUBJECT_LABELS: Record<string, string> = {
  math: "Math",
  science: "Science",
  english: "English",
};

// Local (not UTC) calendar date, to match the backend's date.today().isoformat().
function localDateString(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export default function TodaysQuestions() {
  const [dailySet, setDailySet] = useState<DailySet | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedRound, setSelectedRound] = useState(0);
  const currentDateRef = useRef<string | null>(null);

  useEffect(() => {
    const fetchToday = () => {
      fetch(`${API_BASE}/daily-set?round=${selectedRound}`)
        .then(res => res.json())
        .then((data: DailySet) => {
          currentDateRef.current = data.date;
          setDailySet(data);
        })
        .catch(() => setError("Could not reach the backend. Is it running?"));
    };

    fetchToday();

    // Catches the case where the tab is left open across midnight: a reload
    // already gets fresh data (new mount -> fetchToday runs again), but
    // nothing else would notice the date changed while the tab just sits
    // open. Re-check whenever the tab regains focus (e.g. phone screen
    // turning back on) and refetch only if the calendar date has actually moved on.
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        const todayStr = localDateString(new Date());
        if (currentDateRef.current && currentDateRef.current !== todayStr) {
          setSelectedRound(0); // a new day always starts back on the main set
          fetchToday();
        }
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener(DAILY_SET_CHANGED_EVENT, fetchToday);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener(DAILY_SET_CHANGED_EVENT, fetchToday);
    };
  }, [selectedRound]);

  if (error) return <p className="error">{error}</p>;
  if (!dailySet) return <p>Loading today's questions...</p>;

  return (
    <div className="questions-sheet">
      <RoundTabs selectedRound={selectedRound} onSelectRound={setSelectedRound} showCreateButton />
      <div className="questions-header">
        <h2>
          Today's Questions — {dailySet.date} (Grade {dailySet.grade})
          {dailySet.round > 0 && ` — Extra Set ${dailySet.round}`}
        </h2>
        <button className="no-print" onClick={() => window.print()}>Print</button>
      </div>
      <p className="hint no-print">
        {dailySet.answer_mode === "free_response"
          ? "Write each answer on a separate sheet of paper, numbered to match the question below (e.g. \"1. 12 cm\"). When done, use \"Submit Answer Sheet\" to photograph and grade it."
          : "Answer on a separate sheet of paper, numbering each answer to match the question number below (e.g. \"1. B\"). When done, use \"Submit Answer Sheet\" to photograph and grade it."}
      </p>
      <ol className="questions-list">
        {dailySet.questions.map(q => (
          <li key={q.number} className="question-item">
            <span className="question-subject">{SUBJECT_LABELS[q.subject] ?? q.subject}</span>
            <div className="question-text">{q.question}</div>
            {q.choices ? (
              <ul className="choices-list">
                {Object.entries(q.choices).map(([letter, text]) => (
                  <li key={letter}>
                    <strong>{letter})</strong> {text}
                  </li>
                ))}
              </ul>
            ) : (
              <div className="answer-blank" aria-hidden="true" />
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
