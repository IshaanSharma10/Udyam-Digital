import { useEffect, useState } from "react";
import { NavLink, Outlet, Link } from "react-router-dom";
import { staffLeads } from "../../api/endpoints";
import { ApiError } from "../../api/client";
import { getStaffAuthHeader, setStaffAuth, clearStaffAuth } from "../../api/staffAuth";

function StaffSignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setChecking(true);
    setError(null);
    setStaffAuth(username, password);
    try {
      await staffLeads(); // cheap ping to confirm the credentials are actually accepted
      onSignedIn();
    } catch (err) {
      clearStaffAuth();
      setError(err instanceof ApiError && err.status === 401 ? "Incorrect username or password." : "Could not reach the server.");
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="page" style={{ maxWidth: 400, margin: "80px auto" }}>
      <div className="card card-lg">
        <h1 style={{ fontSize: 20, marginBottom: 4 }}>Staff sign-in</h1>
        <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>
          Back office, insights and order data are staff-only.
        </p>
        <form onSubmit={submit} className="stack" style={{ gap: 10 }}>
          <input
            className="field"
            placeholder="Username"
            value={username}
            autoFocus
            onChange={(e) => setUsername(e.target.value)}
          />
          <input
            className="field"
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {error && <div className="error-box" style={{ fontSize: 13 }}>{error}</div>}
          <button className="btn btn-primary" type="submit" disabled={checking || !username || !password}>
            {checking ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default function StaffLayout() {
  const [status, setStatus] = useState<"checking" | "signed_in" | "signed_out">("checking");

  useEffect(() => {
    if (!getStaffAuthHeader()) {
      setStatus("signed_out");
      return;
    }
    staffLeads()
      .then(() => setStatus("signed_in"))
      .catch(() => {
        clearStaffAuth();
        setStatus("signed_out");
      });
  }, []);

  const linkStyle = ({ isActive }: { isActive: boolean }) => ({
    padding: "8px 14px",
    borderRadius: 10,
    fontWeight: isActive ? 700 : 400,
    background: isActive ? "var(--near-black)" : "transparent",
    color: isActive ? "#fff" : "var(--near-black)",
  });

  if (status === "checking") {
    return <div className="page"><div className="skeleton" style={{ height: 120, marginTop: 80 }} /></div>;
  }

  if (status === "signed_out") {
    return <StaffSignIn onSignedIn={() => setStatus("signed_in")} />;
  }

  return (
    <div className="page">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <div className="row">
          <NavLink to="/staff/leads" style={linkStyle}>Back office</NavLink>
          <NavLink to="/staff/paused" style={linkStyle}>Paused</NavLink>
          <NavLink to="/staff/insights" style={linkStyle}>Insights</NavLink>
          <NavLink to="/staff/simulator" style={linkStyle}>Simulator</NavLink>
        </div>
        <div className="row" style={{ gap: 16 }}>
          <button
            className="btn-ghost"
            style={{ fontSize: 13 }}
            onClick={() => { clearStaffAuth(); setStatus("signed_out"); }}
          >
            Sign out
          </button>
          <Link to="/" className="muted" style={{ fontSize: 14 }}>&larr; Customer view</Link>
        </div>
      </div>
      <Outlet />
    </div>
  );
}
