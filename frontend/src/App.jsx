import { useEffect, useState } from "react";
import { screensFor } from "./screens.js";

const CATEGORIES = ["алергії", "стани", "ліки", "спостереження"];

async function call(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  return { status: response.status, body };
}

function authHeaders(token) {
  return { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
}

export default function App() {
  const [token, setToken] = useState("");
  const [role, setRole] = useState("");
  const [screen, setScreen] = useState("login");
  const [fixtures, setFixtures] = useState(null);

  useEffect(() => {
    call("/demo/fixtures").then((result) => setFixtures(result.body));
  }, []);

  const screens = token ? screensFor(role) : [];

  return (
    <main>
      <h1>ПІС — обмін</h1>
      <p className="note">
        Навчальний прототип. Номер групи, Figma і дату захисту тут не фіксую.
      </p>
      {token ? (
        <div className="row">
          {screens.map((item) => (
            <button key={item} type="button" onClick={() => setScreen(item)}>
              {item}
            </button>
          ))}
          <button
            type="button"
            onClick={() => {
              setToken("");
              setRole("");
              setScreen("login");
            }}
          >
            Вийти
          </button>
        </div>
      ) : null}
      {screen === "login" || !token ? (
        <Login
          hint={fixtures?.password_hint}
          accounts={fixtures?.accounts || []}
          onSuccess={(next) => {
            setToken(next.token);
            setRole(next.role);
            const opened = screensFor(next.role);
            setScreen(opened[0] || "login");
          }}
        />
      ) : null}
      {screen === "consent" && token ? <Consent token={token} /> : null}
      {screen === "doctor" && token ? <Doctor token={token} patients={fixtures?.patients || []} /> : null}
      {screen === "research" && token ? <Research token={token} permits={fixtures?.permits || []} /> : null}
      {screen === "audit" && token ? <Audit token={token} role={role} /> : null}
    </main>
  );
}

function Login({ hint, accounts, onSuccess }) {
  const [email, setEmail] = useState("doctor@example.test");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    const result = await call("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    if (result.status !== 200) {
      setError("Вхід не вдався");
      return;
    }
    setError("");
    onSuccess(result.body);
  }

  return (
    <section>
      <h2>Вхід</h2>
      <p className="note">Пошта і пароль. Далі роль відкриває свої екрани.</p>
      {accounts.length ? (
        <p className="note">
          Навчальні облікові записи: {accounts.map((item) => item.email).join(", ")}. Пароль фікстури: {hint}.
        </p>
      ) : null}
      <form onSubmit={submit}>
        <input value={email} onChange={(event) => setEmail(event.target.value)} />
        <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
        <button type="submit">Увійти</button>
      </form>
      {error ? <p>{error}</p> : null}
    </section>
  );
}

function Consent({ token }) {
  const [purpose, setPurpose] = useState("treatment");
  const [picked, setPicked] = useState([]);
  const [result, setResult] = useState(null);

  function toggle(category) {
    setPicked((current) =>
      current.includes(category) ? current.filter((item) => item !== category) : [...current, category],
    );
  }

  async function send(path) {
    const result = await call(path, {
      method: "POST",
      headers: authHeaders(token),
      body: JSON.stringify({ purpose, categories: picked }),
    });
    setResult(result.body);
  }

  return (
    <section>
      <h2>Згода пацієнта</h2>
      <p className="note">Лікування і дослідження окремо. Категорії окремо. Відкликання журнал не стирає.</p>
      <select value={purpose} onChange={(event) => setPurpose(event.target.value)}>
        <option value="treatment">Лікування</option>
        <option value="research">Дослідження</option>
      </select>
      {CATEGORIES.map((category) => (
        <label key={category}>
          <input type="checkbox" checked={picked.includes(category)} onChange={() => toggle(category)} /> {category}
        </label>
      ))}
      <div className="row">
        <button type="button" onClick={() => send("/consent")}>Надати</button>
        <button type="button" onClick={() => send("/consent/withdraw")}>Відкликати</button>
      </div>
      {result ? <pre>{JSON.stringify(result, null, 2)}</pre> : null}
    </section>
  );
}

function Doctor({ token, patients }) {
  const [patientId, setPatientId] = useState("");
  useEffect(() => {
    if (!patientId && patients[0]) setPatientId(patients[0].id);
  }, [patients, patientId]);
  const [picked, setPicked] = useState(["алергії"]);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState(null);

  async function send(purpose) {
    const result = await call("/exchange/treatment", {
      method: "POST",
      headers: authHeaders(token),
      body: JSON.stringify({
        patient_id: patientId,
        purpose,
        categories: picked,
        reason: purpose === "EMERG" ? reason : null,
      }),
    });
    setResult(result.body);
  }

  return (
    <section>
      <h2>Запит лікаря</h2>
      <p className="note">
        Успіх, відмова, часткова згода і аварійний доступ. Чи входять лабораторії в аварійний шлях, не вирішено: якщо
        відповідь каже observation_included false, спостереження в набір не клав.
      </p>
      <select value={patientId} onChange={(event) => setPatientId(event.target.value)}>
        {patients.map((patient) => (
          <option key={patient.id} value={patient.id}>{patient.label}</option>
        ))}
      </select>
      {CATEGORIES.map((category) => (
        <label key={category}>
          <input
            type="checkbox"
            checked={picked.includes(category)}
            onChange={() =>
              setPicked((current) =>
                current.includes(category) ? current.filter((item) => item !== category) : [...current, category],
              )
            }
          /> {category}
        </label>
      ))}
      <input placeholder="Причина аварійного доступу" value={reason} onChange={(event) => setReason(event.target.value)} />
      <div className="row">
        <button type="button" onClick={() => send("TREAT")}>Запит лікування</button>
        <button type="button" onClick={() => send("EMERG")}>Аварійний доступ</button>
      </div>
      {result ? <Outcome result={result} /> : null}
    </section>
  );
}

function Outcome({ result }) {
  let title = result.result;
  if (result.result === "allow") title = "Успіх";
  if (result.result === "deny") title = "Відмова";
  if (result.result === "partial") title = "Часткова згода";
  if (result.result === "break_glass") title = "Аварійний доступ, склад спостережень не вирішений";
  return (
    <div>
      <p>{title}</p>
      <pre>{JSON.stringify(result, null, 2)}</pre>
    </div>
  );
}

function Research({ token, permits }) {
  const [permitId, setPermitId] = useState("");
  useEffect(() => {
    if (!permitId && permits[0]) setPermitId(permits[0].id);
  }, [permits, permitId]);
  const [result, setResult] = useState(null);

  async function load() {
    const result = await call("/exchange/research", {
      method: "POST",
      headers: authHeaders(token),
      body: JSON.stringify({ permit_id: permitId }),
    });
    setResult(result.body);
  }

  function download() {
    if (!result?.csv) return;
    const blob = new Blob([result.csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "research-snapshot.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section>
      <h2>Дослідник</h2>
      <p className="note">
        Дозвіл, знімок, CSV і відмова, якщо різних пацієнтів менше ніж 5. Код організації і спосіб узагальнення дат у
        файл не кладу: обидва варіанти лишаються відкритими.
      </p>
      <select value={permitId} onChange={(event) => setPermitId(event.target.value)}>
        {permits.map((permit) => (
          <option key={permit.id} value={permit.id}>{permit.label}</option>
        ))}
      </select>
      <div className="row">
        <button type="button" onClick={load}>Отримати знімок</button>
        <button type="button" onClick={download} disabled={!result?.csv}>Завантажити CSV</button>
      </div>
      {result?.result === "denied_small_cell" ? <p>Відмова: у групі менше ніж 5 пацієнтів. Файл не створено.</p> : null}
      {result ? <pre>{JSON.stringify(result, null, 2)}</pre> : null}
    </section>
  );
}

function Audit({ token, role }) {
  const [result, setResult] = useState(null);

  async function load() {
    const result = await call("/audit", { headers: authHeaders(token) });
    setResult(result.body);
  }

  return (
    <section>
      <h2>Журнал аудиту</h2>
      <p className="note">
        {role === "DG" ? "DG бачить усі події." : "Пацієнт бачить лише свої події."}
      </p>
      <button type="button" onClick={load}>Відкрити журнал</button>
      {result ? <pre>{JSON.stringify(result, null, 2)}</pre> : null}
    </section>
  );
}
