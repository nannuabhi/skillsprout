import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { Settings } from "./api";

const GRADE_OPTIONS = [3, 4, 5, 6, 7, 8];

interface SettingsUpdateResponse extends Settings {
  today_status: "no_set_yet" | "unchanged" | "already_graded" | "regenerated";
}

const STATUS_MESSAGES: Record<SettingsUpdateResponse["today_status"], string | null> = {
  no_set_yet: "Saved — today's questions will use this grade.",
  unchanged: null,
  already_graded: "Saved — today's sheet was already graded, so today's set stays as-is. New grade applies from tomorrow.",
  regenerated: "Saved — today's questions have been regenerated for this grade.",
};

export default function GradeSelector() {
  const [gradeLevel, setGradeLevel] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    fetch(`${API_BASE}/settings`)
      .then(res => res.json())
      .then((data: Settings) => setGradeLevel(data.grade_level))
      .catch(() => {});
  }, []);

  const onChange = async (e: React.ChangeEvent<HTMLSelectElement>) => {
    const grade_level = Number(e.target.value);
    setGradeLevel(grade_level);
    setSaving(true);
    setMessage(null);
    try {
      const res = await fetch(`${API_BASE}/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ grade_level }),
      });
      const data: SettingsUpdateResponse = await res.json();
      setMessage(STATUS_MESSAGES[data.today_status]);
    } finally {
      setSaving(false);
    }
  };

  if (gradeLevel === null) return null;

  return (
    <div className="grade-selector-wrap no-print">
      <label className="grade-selector">
        <span className="grade-selector-label">Grade</span>
        <select value={gradeLevel} onChange={onChange} disabled={saving}>
          {GRADE_OPTIONS.map(g => (
            <option key={g} value={g}>{g}</option>
          ))}
        </select>
      </label>
      {message && <span className="grade-selector-note">{message}</span>}
    </div>
  );
}
