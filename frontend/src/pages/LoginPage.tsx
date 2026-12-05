import React, { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api } from "../services/api";
import { setAccessToken } from "../services/auth";

interface LoginPageProps {
  onAuthenticated: () => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({ onAuthenticated }) => {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const result = await api.login(username, password);
      setAccessToken(result.access_token);
      onAuthenticated();
    } catch {
      setError("Sign-in failed. Check your credentials and backend availability.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#070B12] px-4 text-slate-100">
      <form
        onSubmit={submit}
        className="w-full max-w-sm rounded-xl border border-[#1B2538] bg-[#0A0F18] p-7 shadow-2xl"
      >
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-cyan-400">
            <ShieldCheck className="h-5 w-5 text-[#070B12]" />
          </div>
          <div>
            <h1 className="text-lg font-semibold">VIGIL AI</h1>
            <p className="text-xs text-slate-400">Sign in to the audit console</p>
          </div>
        </div>
        <label className="mb-4 block text-sm text-slate-300">
          Username
          <input
            autoComplete="username"
            required
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            className="mt-1.5 w-full rounded-md border border-[#263449] bg-[#0F1623] px-3 py-2 text-sm text-white outline-none focus:border-cyan-500"
          />
        </label>
        <label className="mb-4 block text-sm text-slate-300">
          Password
          <input
            autoComplete="current-password"
            required
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-1.5 w-full rounded-md border border-[#263449] bg-[#0F1623] px-3 py-2 text-sm text-white outline-none focus:border-cyan-500"
          />
        </label>
        {error && <p role="alert" className="mb-4 text-sm text-rose-400">{error}</p>}
        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-md bg-cyan-400 px-3 py-2 text-sm font-semibold text-slate-950 disabled:cursor-wait disabled:opacity-60"
        >
          {submitting ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
};
