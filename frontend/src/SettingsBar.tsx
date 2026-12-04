import { useEffect, useState } from "react";
import { API_BASE } from "./api";
import type { AnswerMode, Settings, TopicGradeOverrides, TopicsBySubject } from "./api";

const GRADE_OPTIONS = [3, 4, 5, 6, 7, 8];
const SUBJECT_OPTIONS: { key: string; label: string }[] = [
  { key: "math", label: "Math" },
  { key: "science", label: "Science" },
  { key: "english", label: "English" },
];

const TOPIC_LABEL_OVERRIDES: Record<string, string> = { gcf: "GCF", lcm: "LCM" };
function topicLabel(topic: string): string {
  if (TOPIC_LABEL_OVERRIDES[topic]) return TOPIC_LABEL_OVERRIDES[topic];
  return topic.split("_").map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}

interface SettingsUpdateResponse extends Settings {
  today_status: "no_set_yet" | "unchanged" | "locked";
}

const STATUS_MESSAGES: Record<SettingsUpdateResponse["today_status"], string | null> = {
  no_set_yet: "Saved — today's questions will use this.",
  unchanged: null,
  locked: "Saved — today's set already exists, so it stays as-is (once a day's questions are shown, they're never changed, even before grading). This applies starting tomorrow.",
};

// Lets an already-open Today's Questions / Answer Key page know to refetch,
// since they only fetch once on mount otherwise and wouldn't notice a
// settings change made from this component.
export const DAILY_SET_CHANGED_EVENT = "skillsprout:daily-set-changed";

export default function SettingsBar() {
  const [gradeLevel, setGradeLevel] = useState<number | null>(null);
  const [subjects, setSubjects] = useState<string[] | null>(null);
  const [topics, setTopics] = useState<string[] | null>(null);
  const [answerMode, setAnswerMode] = useState<AnswerMode | null>(null);
  const [topicGradeOverrides, setTopicGradeOverrides] = useState<TopicGradeOverrides | null>(null);
  const [topicsBySubject, setTopicsBySubject] = useState<TopicsBySubject | null>(null);
  const [topicsExpanded, setTopicsExpanded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    const fetchSettings = () => {
      fetch(`${API_BASE}/settings`)
        .then(res => res.json())
        .then((data: Settings) => {
          setGradeLevel(data.grade_level);
          setSubjects(data.subjects);
          setTopics(data.topics);
          setAnswerMode(data.answer_mode);
          setTopicGradeOverrides(data.topic_grade_overrides);
        })
        .catch(() => {});
    };

    fetchSettings();
    fetch(`${API_BASE}/topics`)
      .then(res => res.json())
      .then((data: TopicsBySubject) => setTopicsBySubject(data))
      .catch(() => {});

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

  const save = async (
    nextGrade: number, nextSubjects: string[], nextTopics: string[] | null, nextAnswerMode: AnswerMode,
    nextTopicGradeOverrides: TopicGradeOverrides | null
  ) => {
    setGradeLevel(nextGrade);
    setSubjects(nextSubjects);
    setTopics(nextTopics);
    setAnswerMode(nextAnswerMode);
    setTopicGradeOverrides(nextTopicGradeOverrides);
    setSaving(true);
    setMessage(null);
    try {
      const res = await fetch(`${API_BASE}/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          grade_level: nextGrade, subjects: nextSubjects, topics: nextTopics, answer_mode: nextAnswerMode,
          topic_grade_overrides: nextTopicGradeOverrides,
        }),
      });
      const data: SettingsUpdateResponse = await res.json();
      // The backend may have dropped topics belonging to a subject that was
      // just deselected, or overrides for a topic no longer active/equal to
      // the base grade - reflect whatever it actually persisted.
      setTopics(data.topics);
      setTopicGradeOverrides(data.topic_grade_overrides);
      setMessage(STATUS_MESSAGES[data.today_status]);
    } finally {
      setSaving(false);
    }
  };

  const onGradeChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (!subjects || !answerMode) return;
    save(Number(e.target.value), subjects, topics, answerMode, topicGradeOverrides);
  };

  const toggleSubject = (key: string) => {
    if (gradeLevel === null || !subjects || !answerMode) return;
    const already = subjects.includes(key);
    if (already && subjects.length === 1) return; // keep at least one subject selected
    const next = already ? subjects.filter(s => s !== key) : [...subjects, key];
    save(gradeLevel, next, topics, answerMode, topicGradeOverrides);
  };

  const relevantTopics = (): string[] => {
    if (!subjects || !topicsBySubject) return [];
    return subjects.flatMap(s => topicsBySubject[s] ?? []);
  };

  const toggleTopic = (key: string) => {
    if (gradeLevel === null || !subjects || !answerMode) return;
    const relevant = relevantTopics();
    const current = topics ?? relevant; // null means "everything" is effectively included
    const isActive = current.includes(key);
    if (isActive && current.length === 1) return; // keep at least one topic active
    const next = isActive ? current.filter(t => t !== key) : [...current, key];
    // If everything relevant ends up included again, that's the same as no restriction.
    save(gradeLevel, subjects, next.length === relevant.length ? null : next, answerMode, topicGradeOverrides);
  };

  const onAnswerModeChange = (mode: AnswerMode) => {
    if (gradeLevel === null || !subjects || mode === answerMode) return;
    save(gradeLevel, subjects, topics, mode, topicGradeOverrides);
  };

  const onTopicGradeChange = (topic: string, grade: number) => {
    if (gradeLevel === null || !subjects || !answerMode) return;
    const next = { ...(topicGradeOverrides ?? {}) };
    if (grade === gradeLevel) {
      delete next[topic]; // back to the base grade - same as no override
    } else {
      next[topic] = grade;
    }
    save(gradeLevel, subjects, topics, answerMode, Object.keys(next).length > 0 ? next : null);
  };

  if (gradeLevel === null || !subjects || !answerMode) return null;

  const relevant = relevantTopics();
  const activeTopics = topics ?? relevant;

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
        {topicsBySubject && relevant.length > 0 && (
          <button
            type="button"
            className="topics-toggle"
            onClick={() => setTopicsExpanded(e => !e)}
          >
            {topicsExpanded ? "Hide topics ▴" : "Customize topics ▾"}
          </button>
        )}
        <div className="answer-mode-filter" title="Multiple choice lets the kid pick from 4 options; free response means they have to write the answer themselves, no choices shown.">
          <button
            type="button"
            className={answerMode === "multiple_choice" ? "active" : ""}
            onClick={() => onAnswerModeChange("multiple_choice")}
            disabled={saving}
          >
            Multiple Choice
          </button>
          <button
            type="button"
            className={answerMode === "free_response" ? "active" : ""}
            onClick={() => onAnswerModeChange("free_response")}
            disabled={saving}
          >
            Free Response
          </button>
        </div>
      </div>

      {topicsExpanded && topicsBySubject && (
        <div className="topic-filter">
          {subjects.map(subj => (
            <div key={subj} className="topic-filter-group">
              <span className="topic-filter-label">{subj}</span>
              <div className="topic-filter-pills">
                {(topicsBySubject[subj] ?? []).map(topic => {
                  const isActive = activeTopics.includes(topic);
                  const overrideGrade = topicGradeOverrides?.[topic];
                  const effectiveGrade = overrideGrade ?? gradeLevel;
                  return (
                    <div key={topic} className="topic-filter-item">
                      <button
                        type="button"
                        className={isActive ? "active" : ""}
                        onClick={() => toggleTopic(topic)}
                        disabled={saving}
                      >
                        {topicLabel(topic)}
                      </button>
                      {isActive && (
                        <select
                          className={`topic-grade-override${overrideGrade !== undefined ? " overridden" : ""}`}
                          value={effectiveGrade}
                          onChange={e => onTopicGradeChange(topic, Number(e.target.value))}
                          disabled={saving}
                          title={`Sample ${topicLabel(topic)} at this grade instead of the base grade (${gradeLevel})`}
                        >
                          {GRADE_OPTIONS.map(g => (
                            <option key={g} value={g}>{g}</option>
                          ))}
                        </select>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      {saving && <span className="settings-note">Saving...</span>}
      {!saving && message && <span className="settings-note">{message}</span>}
    </div>
  );
}
