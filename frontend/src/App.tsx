import { useState } from "react";
import "./App.css";
import TodaysQuestions from "./TodaysQuestions";
import SubmitAnswerSheet from "./SubmitAnswerSheet";
import Progress from "./Progress";
import AnswerKey from "./AnswerKey";
import GradeSelector from "./GradeSelector";

type Tab = "questions" | "submit" | "progress" | "answerKey";

function App() {
  const [tab, setTab] = useState<Tab>("questions");

  return (
    <div className="app">
      <header className="app-header">
        <div className="app-header-top">
          <h1>Skill Sprout</h1>
          <GradeSelector />
        </div>
        <nav className="tabs">
          <button className={tab === "questions" ? "active" : ""} onClick={() => setTab("questions")}>
            Today's Questions
          </button>
          <button className={tab === "submit" ? "active" : ""} onClick={() => setTab("submit")}>
            Submit Answer Sheet
          </button>
          <button className={tab === "answerKey" ? "active" : ""} onClick={() => setTab("answerKey")}>
            Answer Key
          </button>
          <button className={tab === "progress" ? "active" : ""} onClick={() => setTab("progress")}>
            Progress
          </button>
        </nav>
      </header>
      <main>
        {tab === "questions" && <TodaysQuestions />}
        {tab === "submit" && <SubmitAnswerSheet />}
        {tab === "answerKey" && <AnswerKey />}
        {tab === "progress" && <Progress />}
      </main>
    </div>
  );
}

export default App;
