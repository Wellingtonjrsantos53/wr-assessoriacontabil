import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { motion } from "motion/react";
import { AlertCircle, Loader2, LockKeyhole } from "lucide-react";
import { apiPost, ApiError } from "@/lib/api";

interface LoginScreenProps {
  /** data-testid prefix, e.g. "admin-login" or "client-login" */
  testPrefix: string;
  title: string;
  description: string;
  endpoint: string;
  submitLabel: string;
  defaultNext: string;
}

// Only same-origin relative paths are allowed as redirect targets.
function safeNext(fallback: string): string {
  const next = new URLSearchParams(window.location.search).get("next");
  return next && next.startsWith("/") && !next.startsWith("//") ? next : fallback;
}

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401) return "Usuário ou senha inválidos";
    const detail = (err.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
  }
  return "Não foi possível conectar. Tente novamente.";
}

const inputClass =
  "h-12 w-full rounded-lg border border-[#255350] bg-[#0d2e2c] px-4 text-white transition-[border-color,box-shadow] duration-150 outline-none placeholder:text-[#6f8a86] focus:border-[#e2b75f] focus:ring-1 focus:ring-[#e2b75f]";
const labelClass = "text-xs font-semibold tracking-[0.15em] text-[#e2b75f] uppercase";

export default function LoginScreen({ testPrefix, title, description, endpoint, submitLabel, defaultNext }: LoginScreenProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const login = useMutation({
    mutationFn: () => apiPost<unknown>(endpoint, { username: username.trim(), password }),
    onSuccess: () => window.location.assign(safeNext(defaultNext)),
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!login.isPending) login.mutate();
  };

  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#092b29] px-4 py-10 font-sans">
      <div aria-hidden="true" className="pointer-events-none absolute -top-40 -left-32 h-[480px] w-[480px] rounded-full bg-[#e2b75f]/10 blur-3xl" />
      <div aria-hidden="true" className="pointer-events-none absolute -right-40 -bottom-48 h-[520px] w-[520px] rounded-full bg-[#103b39] blur-3xl" />

      <motion.section
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.45, ease: "easeOut" }}
        className="relative w-full max-w-md rounded-2xl border border-[#e2b75f]/25 bg-[#103b39] p-6 shadow-[0_12px_40px_rgba(0,0,0,0.45)] sm:p-10"
        data-testid={`${testPrefix}-card`}
      >
        <div className="mb-8 flex items-center gap-4">
          <span
            className="grid h-14 w-14 place-items-center rounded-xl border-2 border-[#e2b75f] bg-[#092b29] font-heading text-xl font-extrabold tracking-tighter text-[#e2b75f]"
            aria-hidden="true"
          >
            WR
          </span>
          <div>
            <p className={labelClass}>WR Contabilidade</p>
            <h1 className="font-heading text-2xl font-bold tracking-tight text-white" data-testid={`${testPrefix}-title`}>
              {title}
            </h1>
          </div>
        </div>

        <p className="mb-6 text-sm leading-relaxed text-[#b5c9c6]">{description}</p>

        <form onSubmit={onSubmit} className="space-y-5" noValidate data-testid={`${testPrefix}-form`}>
          <div className="space-y-2">
            <label htmlFor={`${testPrefix}-username`} className={labelClass}>
              Usuário de acesso
            </label>
            <input
              id={`${testPrefix}-username`}
              name="username"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Digite seu usuário"
              className={inputClass}
              data-testid={`${testPrefix}-username-input`}
            />
          </div>

          <div className="space-y-2">
            <label htmlFor={`${testPrefix}-password`} className={labelClass}>
              Senha de acesso
            </label>
            <input
              id={`${testPrefix}-password`}
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Digite sua senha"
              className={inputClass}
              data-testid={`${testPrefix}-password-input`}
            />
          </div>

          {login.isError && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-lg border border-[#7f1d1d] bg-[#2a1215] px-4 py-3 text-sm text-[#fca5a5] animate-in fade-in slide-in-from-top-1 duration-150"
              data-testid={`${testPrefix}-error-message`}
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              {errorText(login.error)}
            </div>
          )}

          <button
            type="submit"
            disabled={login.isPending || !username.trim() || !password}
            className="flex h-12 w-full items-center justify-center gap-2 rounded-lg bg-[#e2b75f] font-semibold tracking-wide text-[#092b29] shadow-md shadow-black/20 transition-[background-color,transform,opacity] duration-150 hover:bg-[#cfa34b] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60"
            data-testid={`${testPrefix}-submit-button`}
          >
            {login.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Validando acesso...
              </>
            ) : (
              <>
                <LockKeyhole className="h-4 w-4" aria-hidden="true" /> {submitLabel}
              </>
            )}
          </button>
        </form>

        <a
          href="/wr/index.html"
          className="mt-8 inline-block text-sm text-[#e2b75f] transition-colors duration-150 hover:text-[#f5d38a]"
          data-testid={`${testPrefix}-back-link`}
        >
          ← Voltar ao site institucional
        </a>
      </motion.section>
    </main>
  );
}
