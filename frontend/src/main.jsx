import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const EMPTY_PROFILE = {
  name: "Pilot",
  min_ceiling_ft: 3000,
  min_visibility_sm: 5,
  max_wind_kt: 20,
  max_gust_kt: 25,
  max_crosswind_kt: 10,
  marginal_buffer_pct: 10,
  flight_review_date: "",
  medical_expiry: "",
  passenger_currency_date: "",
  night_currency_date: "",
  ifr_currency_date: ""
};

function Field({ label, children }) {
  return <label className="field"><span>{label}</span>{children}</label>;
}

function App() {
  const [profile, setProfile] = useState(EMPTY_PROFILE);
  const [departure, setDeparture] = useState("KORD");
  const [destination, setDestination] = useState("KMDW");
  const [options, setOptions] = useState({ window_hours: 2, passengers: false, night: false, ifr: false });
  const [briefing, setBriefing] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState("briefing");

  useEffect(() => {
    fetch("/api/profile").then(r => r.ok ? r.json() : null).then(data => data && setProfile(data)).catch(() => {});
  }, []);

  async function runBriefing(event) {
    event?.preventDefault();
    setLoading(true);
    setError("");
    setBriefing(null);
    try {
      const response = await fetch("/api/briefing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ departure, destination, ...options })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not complete the briefing");
      setBriefing(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function saveProfile(event) {
    event.preventDefault();
    setError("");
    try {
      const response = await fetch("/api/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profile)
      });
      if (!response.ok) throw new Error("Could not save settings");
      setProfile(await response.json());
      setPage("briefing");
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="app-shell">
      <header>
        <button className="brand" onClick={() => setPage("briefing")} aria-label="Cleared home">CLEARED</button>
        <nav aria-label="Primary navigation">
          <button className={page === "briefing" ? "active" : ""} onClick={() => setPage("briefing")}>Briefing</button>
          <button className={page === "settings" ? "active" : ""} onClick={() => setPage("settings")}>Minimums & currency</button>
        </nav>
      </header>

      <main>
        {page === "briefing" ? (
          <>
            <section className="hero">
              <p className="eyebrow">Preflight check</p>
              <h1>Am I ready to fly?</h1>
              <p className="subtitle">One check for weather, personal limits, and currency.</p>
            </section>

            <form className="briefing-form" onSubmit={runBriefing}>
              <div className="airport-row">
                <Field label="Departure">
                  <input value={departure} onChange={e => setDeparture(e.target.value.toUpperCase())} aria-label="Departure airport" />
                </Field>
                <span className="route-arrow" aria-hidden="true">→</span>
                <Field label="Destination">
                  <input value={destination} onChange={e => setDestination(e.target.value.toUpperCase())} aria-label="Destination airport" />
                </Field>
              </div>
              <div className="option-row">
                <Field label="Forecast window">
                  <select value={options.window_hours} onChange={e => setOptions({...options, window_hours: Number(e.target.value)})}>
                    {[1,2,3,4,6,8,12].map(hours => <option key={hours} value={hours}>{hours} hour{hours > 1 ? "s" : ""}</option>)}
                  </select>
                </Field>
                {["passengers","night","ifr"].map(option => (
                  <label className="check" key={option}>
                    <input type="checkbox" checked={options[option]} onChange={e => setOptions({...options, [option]: e.target.checked})} />
                    <span>{option === "ifr" ? "IFR" : option[0].toUpperCase() + option.slice(1)}</span>
                  </label>
                ))}
                <button className="primary" type="submit" disabled={loading}>{loading ? "Checking…" : "Check flight"}</button>
              </div>
            </form>

            {error && <div className="alert" role="alert">{error}</div>}
            {loading && <div className="loading" role="status">Retrieving current weather and checking limits…</div>}
            {!briefing && !loading && (
              <section className="empty">
                <div className="empty-mark" aria-hidden="true">✈</div>
                <h2>Ready for a preflight check</h2>
                <p>Enter your departure and destination to combine weather, personal minimums, and currency.</p>
              </section>
            )}
            {briefing && (
              <div className="results">
                <section className={`verdict ${briefing.verdict.toLowerCase().replace("-", "")}`}>
                  <span className="verdict-label">Verdict</span>
                  <strong>{briefing.verdict}</strong>
                  <div className="verdict-copy">
                    {briefing.reasons.length ? <ul>{briefing.reasons.map((reason, i) => <li key={i}>{reason}</li>)}</ul> : <p>No blocking weather or currency issues found.</p>}
                  </div>
                </section>

                {briefing.warnings?.length > 0 && (
                  <section className="warnings"><h2>Warnings</h2>{briefing.warnings.map((warning, i) => <p key={i}>{warning}</p>)}</section>
                )}

                <section className="airport-grid">
                  {briefing.airport_details.map(airport => <AirportCard key={airport.airport} airport={airport} />)}
                </section>

                <section className="currency-panel">
                  <h2>Currency</h2>
                  <div className="currency-grid">
                    {briefing.currency_items.map(item => (
                      <article key={item.item} className="currency-item">
                        <span className={`status-dot ${item.status.toLowerCase().replace(" ", "-")}`}></span>
                        <div><strong>{item.item}</strong><p>{item.reason}</p></div>
                        {item.expiry && <time>{item.expiry}</time>}
                      </article>
                    ))}
                  </div>
                </section>
              </div>
            )}
          </>
        ) : (
          <Settings profile={profile} setProfile={setProfile} saveProfile={saveProfile} />
        )}
      </main>

      <footer><strong>Cleared is a planning aid only.</strong> It does not replace an official weather briefing, and the pilot in command is solely responsible for the decision to fly.</footer>
    </div>
  );
}

function AirportCard({ airport }) {
  const decoded = airport.decoded || {};
  return (
    <article className="airport-card">
      <div className="card-head"><div><p>Airport</p><h2>{airport.airport}</h2></div>{decoded.flight_category && <span className={`category ${decoded.flight_category.toLowerCase()}`}>{decoded.flight_category}</span>}</div>
      {airport.note && <p className="card-note">{airport.note}</p>}
      <div className="weather-summary">
        <span><small>Visibility</small><strong>{decoded.visibility == null ? "Unknown" : `${decoded.visibility} SM`}</strong></span>
        <span><small>Ceiling</small><strong>{decoded.ceiling == null ? "Unknown" : `${decoded.ceiling} ft`}</strong></span>
        <span><small>Wind</small><strong>{decoded.wind_direction == null ? "VRB" : decoded.wind_direction}° / {decoded.wind_speed ?? "—"} kt</strong></span>
      </div>
      <h3>Weather checks</h3>
      <table><tbody>{airport.checks.map(check => (
        <tr key={check.item}><td>{check.item}</td><td>{check.actual == null ? "Unknown" : check.actual}</td><td><span className={`table-status ${check.status.toLowerCase().replace("-", "")}`}>{check.status}</span></td></tr>
      ))}</tbody></table>
      <details><summary>Raw METAR</summary><code>{airport.raw_metar || "No observation returned"}</code></details>
      <details><summary>TAF periods</summary><code>{airport.raw_taf || "No TAF returned"}</code></details>
    </article>
  );
}

function Settings({ profile, setProfile, saveProfile }) {
  const number = key => ({ value: profile[key] ?? "", onChange: e => setProfile({...profile, [key]: e.target.value === "" ? "" : Number(e.target.value)}) });
  const date = key => ({ value: profile[key] || "", onChange: e => setProfile({...profile, [key]: e.target.value || null}) });
  return (
    <form className="settings" onSubmit={saveProfile}>
      <div className="settings-head"><div><p className="eyebrow">Personal limits</p><h1>Minimums & currency</h1></div><button className="primary" type="submit">Save settings</button></div>
      <section className="settings-card"><h2>Weather minimums</h2><div className="form-grid">
        <Field label="Minimum ceiling (ft)"><input type="number" {...number("min_ceiling_ft")} /></Field>
        <Field label="Minimum visibility (SM)"><input type="number" step="0.1" {...number("min_visibility_sm")} /></Field>
        <Field label="Maximum wind (kt)"><input type="number" {...number("max_wind_kt")} /></Field>
        <Field label="Maximum gust (kt)"><input type="number" {...number("max_gust_kt")} /></Field>
        <Field label="Maximum crosswind (kt)"><input type="number" {...number("max_crosswind_kt")} /></Field>
        <Field label="Marginal buffer (%)"><input type="number" {...number("marginal_buffer_pct")} /></Field>
      </div></section>
      <section className="settings-card"><h2>Currency dates</h2><div className="form-grid">
        <Field label="Flight review date"><input type="date" {...date("flight_review_date")} /></Field>
        <Field label="Medical expiry"><input type="date" {...date("medical_expiry")} /></Field>
        <Field label="Third recent passenger landing"><input type="date" {...date("passenger_currency_date")} /></Field>
        <Field label="Third recent night landing"><input type="date" {...date("night_currency_date")} /></Field>
        <Field label="Sixth recent instrument approach"><input type="date" {...date("ifr_currency_date")} /></Field>
      </div></section>
    </form>
  );
}

createRoot(document.getElementById("root")).render(<App />);
