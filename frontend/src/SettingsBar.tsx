import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { Settings } from "./api";

const GRADE_OPTIONS = [3, 4, 5, 6, 7, 8];
const SUBJECT_OPTIONS: { key: string; label: string }[] = [
  { key: "math", label: "Math" },
  { key: "science", label: "Science" },
  { key: "english", label: "English" },
];

interface SettingsUpdateResponse extends Settings {
  today_status: "no_set_yet" | "unchanged" | "already_graded" | "regenerated";
}

const STATUS_MESSAGES: Record<SettingsUpdateResponse["today_status"], string | null> = {
  no_set_yet: "Saved — today's questions will use this.",
  unchanged: null,
  already_graded: "Saved — today's sheet was already graded, so today's set stays as-is. Applies from tomorrow.",
  regenerated: "Saved — today's questions have been updated.",
};

// Lets an already-open Today's Questions / Answer Key page know to refetch,
// since they only fetch once on mount otherwise and wouldn't notice a
// settings change made from this component.
export const DAILY_SET_CHANGED_EVENT = "skillsprout:daily-set-changed";

export default function SettingsBar() {
  const [gradeLevel, setGradeLevel] = useState<number | null>(null);
  const [subjects, setSubjects] = useState<string[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    const fetchSettings = () => {
      fetch(`${API_BASE}/settings`)
        .then(res => res.json())
        .then((data: Settings) => {
          setGradeLevel(data.grade_level);
          setSubjects(data.subjects);
        })
        .catch(() => {});
    };

    fetchSettings();

    // The displayed pills must never silently drift from what's actually
    // saved server-side - it could change from another device, another tab,
    // or (as happened once) a debugging session touching the shared backend.
    // Re-sync whenever this tab regains focus.
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") fetchSettings();
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => document.removeEventListener("visibilitychange", handleVisibilityChange);
  }, []);

  const save = async (nextGrade: number, nextSubjects: string[]) => {
    setGradeLevel(nextGrade);
    setSubjects(nextSubjects);
    setSaving(true);
    setMessage(null);
    try {
      const res = await fetch(`${API_BASE}/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ grade_level: nextGrade, subjects: nextSubjects }),
      });
      const data: SettingsUpdateResponse = await res.json();
      setMessage(STATUS_MESSAGES[data.today_status]);
      if (data.today_status === "regenerated") {
        window.dispatchEvent(new CustomEvent(DAILY_SET_CHANGED_EVENT));
      }
    } finally {
      setSaving(false);
    }
  };

  const onGradeChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (!subjects) return;
    save(Number(e.target.value), subjects);
  };

  const toggleSubject = (key: string) => {
    if (gradeLevel === null || !subjects) return;
    const already = subjects.includes(key);
    if (already && subjects.length === 1) return; // keep at least one subject selected
    const next = already ? subjects.filter(s => s !== key) : [...subjects, key];
    save(gradeLevel, next);
  };

  if (gradeLevel === null || !subjects) return null;

  return (
    <div className="settings-bar no-print">
      <div className="settings-row">
        <label className="grade-selector">
          <span className="grade-selector-label">Grade</span>
          <select value={gradeLevel} onChange={onGradeChange} disabled={saving}>
            {GRADE_OPTIONS.map(g => (
              <option key={g} value={g}>{g}</option>
            ))}
          </select>
        </label>
        <div className="subject-filter">
          {SUBJECT_OPTIONS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              className={subjects.includes(key) ? "active" : ""}
              onClick={() => toggleSubject(key)}
              disabled={saving}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {saving && <span className="settings-note">Saving...</span>}
      {!saving && message && <span className="settings-note">{message}</span>}
    </div>
  );
}
