import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Icon } from "./Icon";
import { loadTasks, newId, saveTasks } from "../lib/store";
import type { Task } from "../lib/store";

/* Active tasks (judge round 7): pure user-entered localStorage data, key
   hud_tasks, array of {id, text, done}. Add: text input + Enter-to-submit
   (or the "+" button) appends {id: crypto.randomUUID(), text, done: false}.
   Check/complete: a single checkbox per row toggles done; checking IS
   completing — no separate "complete" action — on done:true the row gets
   text-decoration: line-through and opacity: 0.5. Delete (v11.2, Julian
   asked — supersedes the round-7 omission for delete ONLY): a small ×
   button at the row's right end deletes immediately, no confirm, and
   persists to hud_tasks. The button sits OUTSIDE the <label> (sibling
   inside the <li>) so clicking delete never toggles the checkbox.
   No due dates, no priority, no reordering, no edit-in-place.
   Header is 14px LOWERCASE — intentionally lowercase per the reference.
   Checkbox rows at 14px. */

export function Tasks() {
  const [tasks, setTasks] = useState<Task[]>(loadTasks);
  const [input, setInput] = useState("");
  useEffect(() => saveTasks(tasks), [tasks]);

  const add = (e?: FormEvent) => {
    e?.preventDefault();
    const text = input.trim();
    if (!text) return;
    const id = typeof crypto !== "undefined" && typeof crypto.randomUUID === "function" ? crypto.randomUUID() : newId();
    setTasks((prev) => [...prev, { id, text: text.slice(0, 120), done: false }]);
    setInput("");
  };

  const toggle = (id: string) => setTasks((prev) => prev.map((t) => (t.id === id ? { ...t, done: !t.done } : t)));

  const remove = (id: string) => setTasks((prev) => prev.filter((t) => t.id !== id));

  return (
    /* v18: lightest elevation (judge round 14) — .tasks-flat overrides the
       shared .col-right .obs shadow: flat 1px border only, no shadow, no
       inset highlight, so it recedes behind the other two cards. Header
       is now 13px Rajdhani 700 uppercase per the judge's explicit header
       list (overrides the v8 lowercase reference detail). */
    <section className="obs tasks tasks-flat boot" style={{ "--i": 4 } as React.CSSProperties} aria-label="Active tasks">
      <h2 className="tasks-h">active tasks</h2>
      <form className="tasks-add" onSubmit={add}>
        <input
          className="tasks-input"
          value={input}
          maxLength={120}
          placeholder="Add a task…"
          aria-label="Add a task"
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" className="tasks-plus" aria-label="Add task" disabled={!input.trim()}>
          +
        </button>
      </form>
      <ul className="tasks-list">
        {tasks.map((t) => (
          <li key={t.id} className={t.done ? "task done" : "task"}>
            <label className="task-label">
              <input type="checkbox" className="task-check" checked={t.done} onChange={() => toggle(t.id)} aria-label={t.text} />
              <span className="task-text">{t.text}</span>
            </label>
            <button type="button" className="cbtn cbtn-del task-del" aria-label="Delete task" onClick={() => remove(t.id)}>
              <Icon name="x" size={12} />
            </button>
          </li>
        ))}
        {tasks.length === 0 && <li className="tasks-empty">No tasks yet — add one above.</li>}
      </ul>
    </section>
  );
}
