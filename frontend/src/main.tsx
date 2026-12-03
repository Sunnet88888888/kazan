import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from "react-router-dom";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Check,
  ChevronRight,
  ClipboardList,
  Gift,
  Heart,
  Home,
  Leaf,
  LogOut,
  MapPin,
  Menu,
  Search,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
} from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { api, imageUrl, queryClient, refresh, setToken } from "./api";
import "./style.css";
import type { components } from './api-schema';

type PublicUser = components['schemas']['PublicUser'];

type Data = Record<string, any>;
const labels: Record<string, string> = {
  DRAFT: "Черновик",
  PENDING_REVIEW: "На согласовании",
  PUBLISHED: "Опубликовано",
  CLOSED: "Закрыто",
  STARTED: "В процессе",
  UNDER_REVIEW: "На проверке",
  CHANGES_REQUESTED: "Нужна доработка",
  APPROVED: "Выполнено",
  REJECTED: "Отклонено",
  REPORT: "Отчёт",
  SURVEY: "Опрос",
  QR: "Код участия",
  ECOLOGY: "Экология",
  VOLUNTEERING: "Волонтёрство",
  SPORT: "Спорт",
  OTHER: "Другое",
};
const date = (value: string) =>
  new Date(value).toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
    timeZone: "Europe/Moscow",
  });
function useData<T = Data>(path: string) {
  return useQuery<T>({ queryKey: [path], queryFn: () => api(path) });
}
function refreshData() {
  void queryClient.invalidateQueries();
}
function Badge({ value }: { value: string }) {
  return <span className={"badge " + value}>{labels[value] || value}</span>;
}
function ErrorBox({ error }: { error: unknown }) {
  return error ? (
    <div role="alert" className="error">
      {error instanceof Error ? error.message : String(error)}
    </div>
  ) : null;
}
function Loading() {
  return <div className="empty">Загружаем данные…</div>;
}
function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="empty">
      <Leaf size={28} />
      <p>{children}</p>
    </div>
  );
}
function Page({
  title,
  sub,
  children,
  action,
}: {
  title: string;
  sub?: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{title}</h1>
          {sub && <p>{sub}</p>}
        </div>
        {action}
      </div>
      {children}
    </>
  );
}
function Action({
  children,
  run,
  className = "button",
}: {
  children: React.ReactNode;
  run: () => Promise<unknown>;
  className?: string;
}) {
  const [pending, setPending] = useState(false),
    [error, setError] = useState<unknown>(null);
  return (
    <span className="action">
      <button
        className={className}
        disabled={pending}
        onClick={async () => {
          setPending(true);
          setError(null);
          try {
            await run();
            refreshData();
          } catch (e) {
            setError(e);
          } finally {
            setPending(false);
          }
        }}
      >
        {pending ? "Подождите…" : children}
      </button>
      <ErrorBox error={error} />
    </span>
  );
}
function Login() {
  const [login, setLogin] = useState("resident1"),
    [password, setPassword] = useState(""),
    [error, setError] = useState<unknown>(null),
    [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  return (
    <div className="login">
      <div className="login-story">
        <div className="brand">
          <Heart fill="currentColor" /> Город говорит спасибо
        </div>
        <div>
          <span className="eyebrow">КАЗАНЬ · ГОРОД ДОБРЫХ ДЕЛ</span>
          <h1>
            Ваши добрые дела.
            <br />
            Наш общий город.
          </h1>
          <p>
            Участвуйте в жизни Казани, делитесь идеями и получайте благодарность
            за свой вклад.
          </p>
        </div>
        <span>Демонстрационная платформа · Школа 21</span>
      </div>
      <form
        className="login-form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const r = await api("/auth/login", "POST", { login, password });
            setToken(r.access_token);
            queryClient.clear();
            navigate(r.user.role === "resident" ? "/app" : "/" + r.user.role);
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <span className="eyebrow">РАДЫ ВАС ВИДЕТЬ</span>
        <h2>Войти в город</h2>
        <p>Используйте тестовый аккаунт из инструкции проекта.</p>
        <label>
          Логин
          <input
            value={login}
            onChange={(e) => setLogin(e.target.value)}
            autoComplete="username"
            required
          />
        </label>
        <label>
          Пароль
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <ErrorBox error={error} />
        <button className="button" disabled={busy}>
          Войти <ArrowRight size={18} />
        </button>
        <small>Баллы и награды используются только для демонстрации.</small>
      </form>
    </div>
  );
}
function Shell({ role }: { role: string }) {
  const me = useData<PublicUser>("/me"),
    [menu, setMenu] = useState(false),
    location = useLocation();
  const navigate = useNavigate();
  if (me.isPending) return <Loading />;
  if (me.error) return <Navigate to="/login" />;
  if (me.data.role !== role)
    return (
      <Navigate
        to={me.data.role === "resident" ? "/app" : "/" + me.data.role}
      />
    );
  const base = role === "resident" ? "/app" : "/" + role;
  const links =
    role === "resident"
      ? [
          [base, "Главная", Home],
          [base + "/tasks", "Задания", ClipboardList],
          [base + "/rewards", "Награды", Gift],
          [base + "/my-tasks", "Мои задания", Check],
          [base + "/wallet", "Баланс", Wallet],
          [base + "/profile", "Профиль", Users],
        ]
      : role === "organizer"
        ? [
            [base, "Обзор", Home],
            [base + "/tasks", "Задания", ClipboardList],
            [base + "/reports", "Отчёты", Check],
            [base + "/analytics", "Аналитика", Sparkles],
          ]
        : [
            [base, "Обзор", Home],
            [base + "/tasks", "Заявки", ClipboardList],
            [base + "/exceptions", "Исключения", ShieldCheck],
            [base + "/rewards", "Награды", Gift],
            [base + "/analytics", "Аналитика", Sparkles],
            [base + "/audit", "Журнал", Menu],
          ];
  return (
    <div className="layout">
      <aside className={menu ? "sidebar open" : "sidebar"}>
        <Link to={base} className="brand">
          <span className="brand-icon">
            <Heart size={24} fill="currentColor" />
          </span>
          <span>
            Город говорит
            <br />
            спасибо
          </span>
        </Link>
        <div className="city">
          <MapPin size={15} /> Казань <span>демо</span>
        </div>
        <nav>
          {links.map(([href, title, Icon]) => {
            const I = Icon as typeof Home;
            return (
              <Link
                key={String(href)}
                onClick={() => setMenu(false)}
                className={location.pathname === href ? "active" : ""}
                to={String(href)}
              >
                <I size={20} />
                {String(title)}
              </Link>
            );
          })}
        </nav>
        <div className="sidebar-note">
          <Leaf size={24} />
          <strong>Каждое дело важно</strong>
          <p>Вместе делаем Казань лучше.</p>
        </div>
        <button
          className="user"
          onClick={async () => {
            await api("/auth/logout", "POST");
            setToken("");
            queryClient.clear();
            navigate("/login");
          }}
        >
          <span className="avatar">{me.data.display_name[0]}</span>
          <span>
            {me.data.display_name}
            <small>
              {role === "resident"
                ? "Житель"
                : role === "organizer"
                  ? "Организатор"
                  : "Модератор"}
            </small>
          </span>
          <LogOut size={17} />
        </button>
      </aside>
      <div className="main">
        <header>
          <button
            className="icon-button mobile-menu"
            aria-label="Меню"
            onClick={() => setMenu(!menu)}
          >
            <Menu />
          </button>
          <span>
            Моя Казань <ChevronRight size={14} /> Город говорит спасибо
          </span>
          <span className="demo">Демо-версия</span>
        </header>
        <main>
          <Outlet />
        </main>
        <footer>
          Город говорит спасибо <span>Добрые дела объединяют.</span>
        </footer>
      </div>
    </div>
  );
}
function TaskCard({ task, staff = false }: { task: Data; staff?: boolean }) {
  const me = queryClient.getQueryData<Data>(["/me"]);
  const prefix = staff ? "/" + me?.role : "/app";
  return (
    <Link className="task-card" to={`${prefix}/tasks/${task.id}`}>
      <div className={"task-art " + task.category}>
        {task.category === "ECOLOGY" ? (
          <Leaf size={56} />
        ) : task.verification_mode === "SURVEY" ? (
          <ClipboardList size={56} />
        ) : (
          <Heart size={56} />
        )}
        <Badge value={task.category} />
        <span className="points">
          +{task.points || "—"} <small>баллов</small>
        </span>
      </div>
      <div className="card-body">
        <small>{task.organization_name}</small>
        <h3>{task.title || "Новое задание"}</h3>
        <p>{task.description}</p>
        <div className="meta">
          <MapPin size={15} />
          {task.location_type === "ONLINE"
            ? "Онлайн"
            : task.address || "Казань"}
        </div>
        <div className="card-bottom">
          <span>
            {task.deadline_at
              ? "До " + date(task.deadline_at)
              : "Срок не задан"}
          </span>
          <Badge
            value={
              staff
                ? task.status
                : task.own_participation?.status || task.verification_mode
            }
          />
        </div>
      </div>
    </Link>
  );
}
function Dashboard() {
  const tasks = useData("/tasks"),
    wallet = useData("/me/wallet"),
    parts = useData("/me/participations"),
    me = useData("/me");
  return (
    <>
      <section className="hero">
        <div>
          <span className="eyebrow">
            ДОБРЫЙ ДЕНЬ, {me.data?.display_name?.toUpperCase() || "КАЗАНЬ"}
          </span>
          <h1>
            Маленькие дела.
            <br />
            Большие перемены.
          </h1>
          <p>
            Выбирайте то, что вам близко.
            <br />
            Город скажет спасибо за ваш вклад.
          </p>
          <Link className="button white" to="/app/tasks">
            Найти доброе дело <ArrowRight size={18} />
          </Link>
        </div>
        <div className="hero-art">
          <Heart size={145} strokeWidth={1} fill="currentColor" />
          <span>Казань начинается с нас</span>
        </div>
      </section>
      <div className="stats">
        <Link to="/app/wallet">
          <span className="stat-icon">
            <Wallet />
          </span>
          <div>
            <span>Ваш баланс</span>
            <strong>
              {wallet.data?.balance ?? 0} <small>баллов</small>
            </strong>
          </div>
          <ChevronRight />
        </Link>
        <Link to="/app/my-tasks">
          <span className="stat-icon green">
            <Check />
          </span>
          <div>
            <span>Добрых дел выполнено</span>
            <strong>
              {parts.data?.items.filter((p: Data) => p.status === "APPROVED")
                .length || 0}
            </strong>
          </div>
          <ChevronRight />
        </Link>
        <Link to="/app/rewards">
          <span className="stat-icon peach">
            <Gift />
          </span>
          <div>
            <span>Спасибо от города</span>
            <strong className="small">Выбрать награду</strong>
          </div>
          <ChevronRight />
        </Link>
      </div>
      <div className="section-heading">
        <div>
          <h2>Городу нужна ваша помощь</h2>
          <p>Ближайшие задания, к которым можно присоединиться</p>
        </div>
        <Link to="/app/tasks">
          Все задания <ArrowRight size={17} />
        </Link>
      </div>
      <ErrorBox error={tasks.error} />
      <div className="cards">
        {tasks.data?.items.slice(0, 3).map((t: Data) => (
          <TaskCard key={t.id} task={t} />
        ))}
      </div>
      <section className="how">
        <h2>Делать добро — просто</h2>
        <div>
          <p>
            <Search />
            <strong>Найдите своё дело</strong>
            <span>В парке, своём районе или онлайн.</span>
          </p>
          <p>
            <Check />
            <strong>Подтвердите участие</strong>
            <span>Отправьте отчёт, ответы или код.</span>
          </p>
          <p>
            <Gift />
            <strong>Получите спасибо</strong>
            <span>Обменяйте баллы на награду.</span>
          </p>
        </div>
      </section>
    </>
  );
}
function TaskList({ staff = false }: { staff?: boolean }) {
  const me = queryClient.getQueryData<Data>(["/me"]);
  const [q, setQ] = useState(""),
    [category, setCategory] = useState(""),
    [mode, setMode] = useState(""),
    [sort, setSort] = useState("deadline");
  const [offset, setOffset] = useState(0);
  useEffect(() => setOffset(0), [q, category, mode, sort]);
  const endpoint = staff
    ? `/${me?.role}/tasks?limit=20&offset=${offset}`
    : `/tasks?q=${encodeURIComponent(q)}&category=${category}&mode=${mode}&sort=${sort}&offset=${offset}`;
  const data = useData(endpoint);
  return (
    <Page
      title={staff ? "Задания города" : "Найдите своё доброе дело"}
      sub={
        staff
          ? "Публикации, заявки и история согласований"
          : "Выберите, как вы хотите помочь Казани"
      }
      action={
        me?.role === "organizer" ? (
          <Link className="button" to="/organizer/tasks/new">
            Создать задание +
          </Link>
        ) : null
      }
    >
      {!staff && (
        <div className="filters">
          <div className="search">
            <Search size={18} />
            <input
              placeholder="Поиск заданий"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          <select
            aria-label="Категория"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="">Все категории</option>
            {["ECOLOGY", "SURVEY", "VOLUNTEERING", "SPORT", "OTHER"].map(
              (c) => (
                <option key={c} value={c}>
                  {labels[c]}
                </option>
              ),
            )}
          </select>
          <select
            aria-label="Способ проверки"
            value={mode}
            onChange={(e) => setMode(e.target.value)}
          >
            <option value="">Любой формат</option>
            {["REPORT", "SURVEY", "QR"].map((c) => (
              <option key={c} value={c}>
                {labels[c]}
              </option>
            ))}
          </select>
          <select
            aria-label="Сортировка"
            value={sort}
            onChange={(e) => setSort(e.target.value)}
          >
            <option value="deadline">Ближайшие по сроку</option>
            <option value="points">Больше баллов</option>
          </select>
        </div>
      )}
      <ErrorBox error={data.error} />
      {data.isPending ? (
        <Loading />
      ) : data.data?.items.length ? (
        <div className="cards">
          {data.data.items.map((t: Data) => (
            <TaskCard key={t.id} task={t} staff={staff} />
          ))}
        </div>
      ) : (
        <Empty>Заданий пока нет. Попробуйте изменить фильтры.</Empty>
      )}
      {data.data && data.data.total > 20 && (
        <div className="row" style={{ marginTop: 24 }}>
          <button
            className="button secondary"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - 20))}
          >
            Назад
          </button>
          <span>
            {offset + 1}–{Math.min(offset + 20, data.data.total)} из{" "}
            {data.data.total}
          </span>
          <button
            className="button secondary"
            disabled={offset + 20 >= data.data.total}
            onClick={() => setOffset(offset + 20)}
          >
            Далее
          </button>
        </div>
      )}
    </Page>
  );
}
function TaskDetail({ staff = false }: { staff?: boolean }) {
  const { id } = useParams(),
    navigate = useNavigate(),
    me = queryClient.getQueryData<Data>(["/me"]);
  const data = useData(staff ? `/${me?.role}/tasks/${id}` : `/tasks/${id}`);
  const [reason, setReason] = useState("");
  if (data.isPending) return <Loading />;
  if (data.error) return <ErrorBox error={data.error} />;
  const t = data.data;
  return (
    <Page title={t.title || "Черновик задания"} sub={t.organization_name}>
      <div className="detail-grid">
        <section className="panel">
          <div className="row">
            <Badge value={t.category} />
            <Badge value={staff ? t.status : t.verification_mode} />
          </div>
          <h2>О задании</h2>
          <p>{t.description}</p>
          <h3>Что нужно сделать</h3>
          <p>{t.conditions}</p>
          <h3>Как подтвердить участие</h3>
          <p>{labels[t.verification_mode]}</p>
          {t.criteria?.map((c: Data) => (
            <p key={c.id} className="criterion">
              <Check size={17} />
              {c.description}
            </p>
          ))}
          {t.reason && (
            <div className="notice">Причина решения: {t.reason}</div>
          )}
          {staff && t.history?.length > 0 && (
            <details>
              <summary>История версий</summary>
              {t.history.map((v: Data) => (
                <p key={v.version}>
                  Версия {v.version} · {labels[v.status]}
                </p>
              ))}
            </details>
          )}
        </section>
        <aside className="panel reward-summary">
          <span>Благодарность за участие</span>
          <strong className="big-points">
            +{t.points} <small>баллов</small>
          </strong>
          <p>
            <MapPin size={17} />{" "}
            {t.location_type === "ONLINE" ? "Онлайн" : t.address}
          </p>
          <p>До {t.deadline_at ? date(t.deadline_at) : "—"}</p>
          {!staff && (
            <Action
              run={async () => {
                const p = await api(`/tasks/${id}/participations`, "POST");
                navigate(`/app/participations/${p.id}`);
              }}
            >
              {t.own_participation ? "Посмотреть участие" : "Участвовать"}{" "}
              <ArrowRight size={18} />
            </Action>
          )}
          {staff && me?.role === "organizer" && (
            <>
              {["DRAFT", "CHANGES_REQUESTED"].includes(t.status) && (
                <Link className="button" to={`/organizer/tasks/${id}/edit`}>
                  Редактировать
                </Link>
              )}
              {t.status === "DRAFT" && (
                <Action
                  run={() =>
                    api(`/organizer/tasks/${id}/submit`, "POST", {
                      expected_version: t.version,
                    })
                  }
                >
                  На согласование
                </Action>
              )}
              {t.status === "PUBLISHED" && (
                <Action
                  className="button secondary"
                  run={() =>
                    api(`/organizer/tasks/${id}/close`, "POST", {
                      expected_version: t.version,
                    })
                  }
                >
                  Закрыть задание
                </Action>
              )}
              {t.verification_mode === "QR" && (
                <Link to={`/organizer/tasks/${id}/codes`}>
                  Выдать код участия →
                </Link>
              )}
            </>
          )}
          {staff &&
            me?.role === "moderator" &&
            t.status === "PENDING_REVIEW" && (
              <>
                <label>
                  Комментарий
                  <textarea
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                <Action
                  run={() =>
                    api(`/moderator/tasks/${id}/decision`, "POST", {
                      action: "APPROVE",
                      expected_version: t.version,
                    })
                  }
                >
                  Согласовать
                </Action>
                <Action
                  className="button secondary"
                  run={() =>
                    api(`/moderator/tasks/${id}/decision`, "POST", {
                      action: "RETURN",
                      expected_version: t.version,
                      reason,
                    })
                  }
                >
                  Вернуть на доработку
                </Action>
              </>
            )}
        </aside>
      </div>
    </Page>
  );
}
const defaultTask = (): Data => ({
  title: "",
  description: "",
  conditions: "",
  category: "ECOLOGY",
  location_type: "OFFLINE",
  address: "Казань",
  points: 25,
  verification_mode: "REPORT",
  start_at: new Date().toISOString().slice(0, 16),
  deadline_at: new Date(Date.now() + 604800000).toISOString().slice(0, 16),
  repeat_policy: "ONCE",
  criteria: [
    {
      id: "c1",
      type: "TEXT_MIN_LENGTH",
      min_length: 50,
      required: true,
      description: "Опишите выполненную работу минимум в 50 символах",
    },
  ],
  survey_schema: {
    questions: [
      {
        id: "q1",
        title: "Что вы думаете?",
        type: "SINGLE_CHOICE",
        required: true,
        options: [
          { id: "a1", label: "Да" },
          { id: "a2", label: "Нет" },
        ],
      },
    ],
  },
});
function TaskEditor() {
  const { id } = useParams(),
    navigate = useNavigate(),
    [form, setForm] = useState<Data>(defaultTask),
    [error, setError] = useState<unknown>(null),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (id)
      api(`/organizer/tasks/${id}`)
        .then((t) =>
          setForm({
            ...t,
            start_at: t.start_at?.slice(0, 16),
            deadline_at: t.deadline_at?.slice(0, 16),
          }),
        )
        .catch(setError);
  }, [id]);
  function field(key: string, value: unknown) {
    setForm({ ...form, [key]: value });
  }
  return (
    <Page
      title={id ? "Редактировать задание" : "Новое доброе дело"}
      sub="Сохраните черновик и отправьте готовое задание на согласование"
    >
      <form
        className="panel form-wide"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const body = {
              ...form,
              start_at: new Date(form.start_at).toISOString(),
              deadline_at: new Date(form.deadline_at).toISOString(),
              expected_version: form.version,
              criteria:
                form.verification_mode === "REPORT" ? form.criteria : [],
              survey_schema:
                form.verification_mode === "SURVEY" ? form.survey_schema : null,
            };
            const t = await api(
              id ? `/organizer/tasks/${id}` : "/organizer/tasks",
              id ? "PATCH" : "POST",
              body,
            );
            navigate(`/organizer/tasks/${t.id}`);
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Название
          <input
            value={form.title}
            onChange={(e) => field("title", e.target.value)}
            maxLength={120}
          />
        </label>
        <label>
          Польза для города
          <textarea
            value={form.description}
            onChange={(e) => field("description", e.target.value)}
          />
        </label>
        <label>
          Условия участия
          <textarea
            value={form.conditions}
            onChange={(e) => field("conditions", e.target.value)}
          />
        </label>
        <div className="form-row">
          <label>
            Категория
            <select
              value={form.category}
              onChange={(e) => field("category", e.target.value)}
            >
              {["ECOLOGY", "SURVEY", "VOLUNTEERING", "SPORT", "OTHER"].map(
                (c) => (
                  <option key={c} value={c}>
                    {labels[c]}
                  </option>
                ),
              )}
            </select>
          </label>
          <label>
            Баллы
            <input
              type="number"
              min="1"
              max="1000"
              value={form.points}
              onChange={(e) => field("points", Number(e.target.value))}
            />
          </label>
        </div>
        <div className="form-row">
          <label>
            Начало
            <input
              type="datetime-local"
              value={form.start_at}
              onChange={(e) => field("start_at", e.target.value)}
            />
          </label>
          <label>
            Срок
            <input
              type="datetime-local"
              value={form.deadline_at}
              onChange={(e) => field("deadline_at", e.target.value)}
            />
          </label>
        </div>
        <div className="form-row">
          <label>
            Формат
            <select
              value={form.location_type}
              onChange={(e) => field("location_type", e.target.value)}
            >
              <option value="OFFLINE">Офлайн</option>
              <option value="ONLINE">Онлайн</option>
            </select>
          </label>
          <label>
            Место
            <input
              value={form.address}
              onChange={(e) => field("address", e.target.value)}
            />
          </label>
        </div>
        <label>
          Подтверждение
          <select
            value={form.verification_mode}
            onChange={(e) => field("verification_mode", e.target.value)}
          >
            {["REPORT", "SURVEY", "QR"].map((c) => (
              <option key={c} value={c}>
                {labels[c]}
              </option>
            ))}
          </select>
        </label>
        {form.verification_mode === "REPORT" && (
          <>
            <label>
              Минимум символов в отчёте
              <input
                type="number"
                min="10"
                max="2000"
                value={
                  form.criteria?.find((c: Data) => c.type === "TEXT_MIN_LENGTH")
                    ?.min_length || 50
                }
                onChange={(e) =>
                  field("criteria", [
                    {
                      id: "c1",
                      type: "TEXT_MIN_LENGTH",
                      min_length: Number(e.target.value),
                      required: true,
                      description: `Минимум ${e.target.value} символов`,
                    },
                    ...form.criteria.filter(
                      (c: Data) => c.type !== "TEXT_MIN_LENGTH",
                    ),
                  ])
                }
              />
            </label>
            <label>
              Критерий проверки фотографии (необязательно)
              <input
                value={
                  form.criteria?.find(
                    (c: Data) => c.type === "AI_VISUAL_CRITERION",
                  )?.description || ""
                }
                onChange={(e) =>
                  field("criteria", [
                    ...form.criteria.filter(
                      (c: Data) => c.type !== "AI_VISUAL_CRITERION",
                    ),
                    ...(e.target.value
                      ? [
                          {
                            id: "photo",
                            type: "AI_VISUAL_CRITERION",
                            description: e.target.value,
                            required: true,
                          },
                        ]
                      : []),
                  ])
                }
              />
            </label>
          </>
        )}
        {form.verification_mode === "SURVEY" && (
          <SurveyEditor
            value={form.survey_schema}
            change={(v) => field("survey_schema", v)}
          />
        )}
        <ErrorBox error={error} />
        <button className="button" disabled={busy}>
          Сохранить черновик
        </button>
      </form>
    </Page>
  );
}
function SurveyEditor({
  value,
  change,
}: {
  value: Data;
  change: (v: Data) => void;
}) {
  const questions = value?.questions || [];
  function update(i: number, key: string, val: unknown) {
    change({
      questions: questions.map((q: Data, j: number) =>
        i === j ? { ...q, [key]: val } : q,
      ),
    });
  }
  return (
    <div className="survey-editor">
      <h3>Вопросы анкеты</h3>
      {questions.map((q: Data, i: number) => (
        <div className="panel" key={q.id}>
          <label>
            Вопрос {i + 1}
            <input
              value={q.title}
              onChange={(e) => update(i, "title", e.target.value)}
            />
          </label>
          <label>
            Тип ответа
            <select
              value={q.type}
              onChange={(e) => update(i, "type", e.target.value)}
            >
              <option value="SINGLE_CHOICE">Один вариант</option>
              <option value="MULTI_CHOICE">Несколько вариантов</option>
              <option value="TEXT">Текст</option>
            </select>
          </label>
          <label className="choice">
            <input
              type="checkbox"
              checked={q.required}
              onChange={(e) => update(i, "required", e.target.checked)}
            />
            Обязательный
          </label>
          {q.type !== "TEXT" && (
            <label>
              Варианты, по одному в строке
              <textarea
                value={q.options.map((o: Data) => o.label).join("\n")}
                onChange={(e) =>
                  update(
                    i,
                    "options",
                    e.target.value
                      .split("\n")
                      .map((label, j) => ({ id: `a${j}`, label })),
                  )
                }
              />
            </label>
          )}
          <button
            type="button"
            className="text-button"
            onClick={() =>
              change({
                questions: questions.filter((_: Data, j: number) => j !== i),
              })
            }
          >
            Удалить вопрос
          </button>
        </div>
      ))}
      {questions.length < 10 && (
        <button
          type="button"
          className="button secondary"
          onClick={() =>
            change({
              questions: [
                ...questions,
                {
                  id: crypto.randomUUID(),
                  title: "",
                  type: "TEXT",
                  required: true,
                  options: [],
                },
              ],
            })
          }
        >
          Добавить вопрос
        </button>
      )}
    </div>
  );
}
function MyTasks() {
  const data = useData("/me/participations"),
    [filter, setFilter] = useState("");
  return (
    <Page title="Мои добрые дела" sub="Результаты, статусы и обратная связь">
      <div className="tabs">
        {[
          "",
          "STARTED",
          "UNDER_REVIEW",
          "CHANGES_REQUESTED",
          "APPROVED",
          "REJECTED",
        ].map((s) => (
          <button
            className={filter === s ? "selected" : ""}
            key={s}
            onClick={() => setFilter(s)}
          >
            {labels[s] || "Все"}
          </button>
        ))}
      </div>
      <ErrorBox error={data.error} />
      {data.isPending ? (
        <Loading />
      ) : data.data?.items.length ? (
        <div className="list">
          {data.data.items
            .filter((p: Data) => !filter || p.status === filter)
            .map((p: Data) => (
              <Link
                className="list-item"
                key={p.id}
                to={`/app/participations/${p.id}`}
              >
                <div>
                  <h3>{p.snapshot.title}</h3>
                  <p>
                    {p.decision_reason || labels[p.snapshot.verification_mode]}
                  </p>
                </div>
                <Badge value={p.status} />
                <ChevronRight size={18} />
              </Link>
            ))}
        </div>
      ) : (
        <Empty>
          Ваше первое доброе дело ещё впереди. Загляните в каталог заданий.
        </Empty>
      )}
    </Page>
  );
}
function Photo({ id }: { id: string }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let active = true,
      object = "";
    imageUrl(id).then((u) => {
      object = u;
      if (active) setUrl(u);
      else URL.revokeObjectURL(u);
    });
    return () => {
      active = false;
      if (object) URL.revokeObjectURL(object);
    };
  }, [id]);
  return url ? (
    <a href={url} target="_blank" rel="noreferrer">
      <img className="evidence" src={url} alt="Фотография отчёта" />
    </a>
  ) : null;
}
function ParticipationView({
  staff = false,
  exception = false,
}: {
  staff?: boolean;
  exception?: boolean;
}) {
  const { id } = useParams();
  const data = useData(
    exception
      ? `/moderator/exceptions/${id}`
      : staff
        ? `/organizer/reports/${id}`
        : `/participations/${id}`,
  );
  const [text, setText] = useState(""),
    [files, setFiles] = useState<File[]>([]),
    [answers, setAnswers] = useState<Data>({}),
    [code, setCode] = useState(""),
    [reason, setReason] = useState(""),
    [key, setKey] = useState(crypto.randomUUID());
  if (data.isPending) return <Loading />;
  if (data.error) return <ErrorBox error={data.error} />;
  const p = data.data,
    mode = p.snapshot.verification_mode,
    can = !staff && ["STARTED", "CHANGES_REQUESTED"].includes(p.status);
  return (
    <Page title={p.snapshot.title} sub={staff ? p.user_name : "Ваше участие"}>
      <section className="panel">
        <div className="row">
          <Badge value={p.status} />
          {p.credited_points > 0 && (
            <strong className="earned">+{p.credited_points} баллов</strong>
          )}
        </div>
        {p.decision_reason && <div className="notice">{p.decision_reason}</div>}
        <p>{p.snapshot.conditions}</p>
        {can && mode === "REPORT" && (
          <>
            <label>
              Расскажите о выполненной работе
              <textarea
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  setKey(crypto.randomUUID());
                }}
                placeholder="Что вы сделали и какой результат получили?"
                maxLength={2000}
              />
            </label>
            {p.snapshot.criteria?.map((c: Data) => (
              <small key={c.id} className="help">
                {c.description}
              </small>
            ))}
            <label>
              Фотографии (до 3, по 10 МБ)
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                multiple
                onChange={(e) => {
                  setFiles(Array.from(e.target.files || []));
                  setKey(crypto.randomUUID());
                }}
              />
            </label>
            <p>{files.map((f) => f.name).join(", ")}</p>
            <Action
              run={async () => {
                const body = new FormData();
                body.append("text", text);
                files.forEach((f) => body.append("attachments", f));
                await api(`/participations/${id}/reports`, "POST", body, key);
              }}
            >
              Отправить отчёт <ArrowRight size={17} />
            </Action>
          </>
        )}
        {can && mode === "SURVEY" && (
          <>
            {p.snapshot.survey_schema.questions.map((q: Data) => (
              <fieldset key={q.id}>
                <legend>
                  {q.title} {q.required ? "*" : ""}
                </legend>
                {q.type === "TEXT" ? (
                  <textarea
                    value={answers[q.id] || ""}
                    onChange={(e) =>
                      setAnswers({ ...answers, [q.id]: e.target.value })
                    }
                  />
                ) : (
                  q.options.map((o: Data) => (
                    <label className="choice" key={o.id}>
                      <input
                        type={q.type === "MULTI_CHOICE" ? "checkbox" : "radio"}
                        name={q.id}
                        checked={
                          q.type === "MULTI_CHOICE"
                            ? (answers[q.id] || []).includes(o.id)
                            : answers[q.id] === o.id
                        }
                        onChange={(e) =>
                          setAnswers({
                            ...answers,
                            [q.id]:
                              q.type === "MULTI_CHOICE"
                                ? e.target.checked
                                  ? [...(answers[q.id] || []), o.id]
                                  : (answers[q.id] || []).filter(
                                      (v: string) => v !== o.id,
                                    )
                                : o.id,
                          })
                        }
                      />
                      {o.label}
                    </label>
                  ))
                )}
              </fieldset>
            ))}
            <Action
              run={() =>
                api(`/participations/${id}/survey`, "POST", {
                  answers: Object.entries(answers).map(
                    ([question_id, value]) => ({ question_id, value }),
                  ),
                })
              }
            >
              Отправить ответы
            </Action>
          </>
        )}
        {can && mode === "QR" && (
          <>
            <label>
              Персональный код от организатора
              <input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                autoComplete="off"
              />
            </label>
            <Action
              run={() =>
                api(`/participations/${id}/code`, "POST", { token: code })
              }
            >
              Подтвердить участие
            </Action>
          </>
        )}
        {p.submissions.map((s: Data) => (
          <article className="submission" key={s.id}>
            <h3>Отчёт · версия {s.attempt}</h3>
            <p className="preserve">{s.text}</p>
            {s.text && can && (
              <button className="text-button" onClick={() => setText(s.text)}>
                Использовать этот текст
              </button>
            )}
            <div className="photos">
              {s.attachments.map((a: string) => (
                <Photo id={a} key={a} />
              ))}
            </div>
            {s.result?.rule_results?.map((r: Data) => (
              <p key={r.rule_id}>
                {r.result === "PASS" ? "✓" : "!"} {r.reason}
              </p>
            ))}
            {s.result?.risk_flags?.map((f: string) => (
              <p className="notice" key={f}>
                {f}
              </p>
            ))}
            {s.ai && (
              <div className="ai-result">
                <h3>
                  <Sparkles size={18} /> Рекомендация GigaChat
                </h3>
                <p>{s.ai.recommendation}</p>
                {s.ai.criteria_results?.map((r: Data) => (
                  <p key={r.criteria_id}>
                    {r.result} — {r.evidence}
                  </p>
                ))}
                {s.ai.flags?.map((f: string) => (
                  <p key={f}>{f}</p>
                ))}
                <small>Решение принимает сотрудник.</small>
              </div>
            )}
          </article>
        ))}
        {staff &&
          p.status === "UNDER_REVIEW" &&
          (!p.escalated || exception) && (
            <div className="decision">
              <label>
                Причина / комментарий
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <div className="row">
                {[
                  "APPROVE",
                  "RETURN",
                  "REJECT",
                  ...(exception ? ["HAND_BACK"] : ["ESCALATE"]),
                ].map((action) => (
                  <Action
                    key={action}
                    className={
                      action === "APPROVE" ? "button" : "button secondary"
                    }
                    run={() =>
                      api(
                        exception
                          ? `/moderator/exceptions/${id}/resolve`
                          : `/organizer/reports/${id}/${action === "ESCALATE" ? "escalate" : "decision"}`,
                        "POST",
                        { action, reason, expected_version: p.version },
                      )
                    }
                  >
                    {
                      {
                        APPROVE: "Принять",
                        RETURN: "На доработку",
                        REJECT: "Отклонить",
                        ESCALATE: "Модератору",
                        HAND_BACK: "Организатору",
                      }[action]
                    }
                  </Action>
                ))}
              </div>
            </div>
          )}
      </section>
    </Page>
  );
}
function Rewards() {
  const data = useData("/rewards");
  return (
    <Page
      title="Спасибо за ваш вклад"
      sub="Награды от города и партнёров за добрые дела"
    >
      <ErrorBox error={data.error} />
      <div className="cards">
        {data.data?.items.map((r: Data) => (
          <Link className="task-card" key={r.id} to={"/app/rewards/" + r.id}>
            <div className="reward-art">
              <Gift size={64} />
              <span className="badge">Тестовая награда</span>
            </div>
            <div className="card-body">
              <small>{r.provider_name}</small>
              <h3>{r.title}</h3>
              <p>{r.description}</p>
              <div className="card-bottom">
                <strong>{r.price} баллов</strong>
                <span>
                  {r.available ? "Доступно " + r.available : "Закончились"}
                </span>
              </div>
            </div>
          </Link>
        ))}
      </div>
      {data.isPending && <Loading />}
    </Page>
  );
}
function RewardDetail() {
  const { id } = useParams(),
    data = useData("/rewards/" + id),
    wallet = useData("/me/wallet"),
    [key, setKey] = useState(crypto.randomUUID()),
    [result, setResult] = useState<Data | null>(null),
    [confirm, setConfirm] = useState(false);
  if (data.isPending) return <Loading />;
  if (data.error) return <ErrorBox error={data.error} />;
  const r = data.data;
  return (
    <Page title={r.title} sub={r.provider_name}>
      <section className="panel reward-detail">
        <div className="reward-art">
          <Gift size={100} />
        </div>
        <div>
          <p>{r.description}</p>
          <strong className="big-points">
            {r.price} <small>баллов</small>
          </strong>
          <p>Ваш баланс: {wallet.data?.balance || 0}</p>
          {result ? (
            <div className="success">
              <h3>Город говорит спасибо!</h3>
              <code>{result.code}</code>
              <p>Баланс: {result.balance} баллов</p>
              <Link to="/app/my-rewards">Мои награды →</Link>
            </div>
          ) : (
            <>
              <label className="choice">
                <input
                  type="checkbox"
                  checked={confirm}
                  onChange={(e) => setConfirm(e.target.checked)}
                />
                Подтверждаю списание {r.price} баллов
              </label>
              {confirm && (
                <Action
                  run={async () => {
                    try {
                      setResult(
                        await api(
                          `/rewards/${id}/redeem`,
                          "POST",
                          { expected_price: r.price },
                          key,
                        ),
                      );
                    } catch (e) {
                      if (e instanceof Error && e.message.includes("Цена")) {
                        setConfirm(false);
                        setKey(crypto.randomUUID());
                        refreshData();
                      }
                      throw e;
                    }
                  }}
                >
                  Получить награду
                </Action>
              )}
              {!r.can_redeem && (
                <p className="help">
                  {r.available
                    ? `Не хватает ${Math.max(0, r.price - (wallet.data?.balance || 0))} баллов`
                    : "Награда закончилась"}
                </p>
              )}
            </>
          )}
        </div>
      </section>
    </Page>
  );
}
function WalletPage() {
  const wallet = useData("/me/wallet"),
    ledger = useData("/me/ledger");
  return (
    <Page title="Баланс и история" sub="Все начисления и обмены в одном месте">
      <div className="balance-panel">
        <Wallet />
        <span>Доступно</span>
        <strong>{wallet.data?.balance || 0} баллов</strong>
        <Link to="/app/rewards">Выбрать награду →</Link>
      </div>
      <div className="list">
        {ledger.data?.items.map((r: Data) => (
          <div className="list-item" key={r.id}>
            <div>
              <h3>{r.title}</h3>
              <small>{date(r.created_at)}</small>
            </div>
            <strong className={r.delta > 0 ? "earned" : ""}>
              {r.delta > 0 ? "+" : ""}
              {r.delta}
            </strong>
          </div>
        ))}
      </div>
      {ledger.data?.items.length === 0 && (
        <Empty>Здесь появится история ваших добрых дел и наград.</Empty>
      )}
    </Page>
  );
}
function MyRewards() {
  const data = useData("/me/redemptions");
  return (
    <Page title="Мои награды" sub="Сохранённые тестовые промокоды">
      <ErrorBox error={data.error} />
      {data.data?.items.map((r: Data) => (
        <div className="panel coupon" key={r.id}>
          <Gift />
          <div>
            <h3>{r.title}</h3>
            <p>{r.description}</p>
            <code>{r.code}</code>
            <small>Получено {date(r.issued_at)}</small>
          </div>
          <Action
            className="button secondary"
            run={() => navigator.clipboard.writeText(r.code)}
          >
            Копировать
          </Action>
        </div>
      ))}
      {data.data?.items.length === 0 && (
        <Empty>Обменяйте баллы на первую награду.</Empty>
      )}
    </Page>
  );
}
function Profile() {
  const me = useData("/me");
  return (
    <Page title="Мой профиль">
      <div className="panel">
        <span className="avatar large">{me.data?.display_name[0]}</span>
        <h2>{me.data?.display_name}</h2>
        <p>Тестовый аккаунт жителя Казани</p>
        <div className="row">
          <Link className="button" to="/app/my-rewards">
            Мои награды
          </Link>
          <Link className="button secondary" to="/app/wallet">
            История баллов
          </Link>
        </div>
      </div>
    </Page>
  );
}
function StaffHome() {
  const me = queryClient.getQueryData<Data>(["/me"]),
    data = useData(`/${me?.role}/analytics`);
  return (
    <Page
      title={
        me?.role === "organizer"
          ? "Дела, которые меняют город"
          : "Город под вашим вниманием"
      }
      sub="Участие жителей и результаты программы"
    >
      <AnalyticsContent data={data.data} />
      <div className="section-heading">
        <h2>Рабочие очереди</h2>
      </div>
      <div className="stats">
        <Link to={`/${me?.role}/tasks`}>
          <ClipboardList />
          <strong>
            {me?.role === "organizer" ? "Мои задания" : "Заявки на публикацию"}
          </strong>
          <ArrowRight />
        </Link>
        <Link
          to={`/${me?.role}/${me?.role === "organizer" ? "reports" : "exceptions"}`}
        >
          <ShieldCheck />
          <strong>
            {me?.role === "organizer"
              ? "Проверить отчёты"
              : "Разобрать исключения"}
          </strong>
          <ArrowRight />
        </Link>
      </div>
    </Page>
  );
}
function AnalyticsContent({ data }: { data?: Data }) {
  return (
    <>
      <div className="stats">
        {[
          ["Участий", data?.started],
          ["Подтверждено", data?.approved],
          [
            "Автоматически",
            data?.auto_percent == null ? "—" : data.auto_percent + "%",
          ],
        ].map(([title, value]) => (
          <div key={String(title)}>
            <span>{title}</span>
            <strong>{value ?? 0}</strong>
          </div>
        ))}
      </div>
      <div className="panel">
        <h3>Эффективность проверки</h3>
        <p>
          Начислено {data?.credited_points || 0} баллов · автоматических
          подтверждений {data?.auto_approved || 0}
        </p>
        <p>
          Медиана проверки:{" "}
          {data?.median_seconds == null
            ? "нет данных"
            : data.median_seconds.toFixed(1) + " с"}{" "}
          · p95:{" "}
          {data?.p95_seconds == null
            ? "нет данных"
            : data.p95_seconds.toFixed(1) + " с"}
        </p>
        <p>
          Модель экономии: {data?.estimated_hours_saved || 0} ч при
          предположении 3 минуты на ручную проверку.
        </p>
        <small>
          Данные демонстрационной платформы. Расчётная экономия, не измеренный
          эффект для города.
        </small>
      </div>
    </>
  );
}
function Analytics() {
  const me = queryClient.getQueryData<Data>(["/me"]),
    data = useData(`/${me?.role}/analytics`);
  return (
    <Page title="Аналитика">
      <ErrorBox error={data.error} />
      <AnalyticsContent data={data.data} />
    </Page>
  );
}
function ReportList({ exception = false }: { exception?: boolean }) {
  const data = useData(
    exception ? "/moderator/exceptions" : "/organizer/reports",
  );
  return (
    <Page
      title={exception ? "Очередь исключений" : "Отчёты участников"}
      sub="Условия, доказательства и объяснимые решения"
    >
      <ErrorBox error={data.error} />
      <div className="list">
        {data.data?.items.map((p: Data) => (
          <Link
            className="list-item"
            key={p.id}
            to={`${exception ? "/moderator/exceptions" : "/organizer/reports"}/${p.id}`}
          >
            <div>
              <h3>{p.snapshot.title}</h3>
              <p>
                {p.user_name} {p.escalated ? "· Передано модератору" : ""}
              </p>
            </div>
            <Badge value={p.status} />
            <ChevronRight />
          </Link>
        ))}
      </div>
      {data.data?.items.length === 0 && (
        <Empty>Очередь пуста. Новые отчёты появятся здесь.</Empty>
      )}
    </Page>
  );
}
function Codes() {
  const { id } = useParams(),
    data = useData(`/organizer/tasks/${id}/participants`),
    [issued, setIssued] = useState<Data | null>(null);
  return (
    <Page
      title="Подтверждение участия"
      sub="Выдавайте персональный код после проверки присутствия"
    >
      <div className="list">
        {data.data?.items.map((p: Data) => (
          <div className="list-item" key={p.id}>
            <div>
              <h3>{p.user_name}</h3>
              <Badge value={p.status} />
            </div>
            <Action
              run={async () =>
                setIssued(
                  await api(`/organizer/tasks/${id}/tokens`, "POST", {
                    participation_id: p.id,
                  }),
                )
              }
            >
              Выдать код
            </Action>
          </div>
        ))}
      </div>
      {issued && (
        <div className="panel code-panel">
          <QRCodeSVG value={issued.token} />
          <code>{issued.token}</code>
          <p>
            Действует до{" "}
            {new Date(issued.expires_at).toLocaleTimeString("ru-RU")}
          </p>
          <Action
            className="button secondary"
            run={async () => {
              await api(`/organizer/tokens/${issued.id}/revoke`, "POST");
              setIssued(null);
            }}
          >
            Отозвать
          </Action>
        </div>
      )}
    </Page>
  );
}
function AuditPage() {
  const data = useData("/moderator/audit");
  return (
    <Page title="Журнал действий">
      <div className="list">
        {data.data?.items.map((a: Data) => (
          <div className="list-item" key={a.id}>
            <div>
              <h3>{a.action}</h3>
              <small>{a.object_id}</small>
              {a.reason && <p>{a.reason}</p>}
            </div>
            <span>{date(a.created_at)}</span>
          </div>
        ))}
      </div>
    </Page>
  );
}
function ManageRewards() {
  const data = useData("/moderator/rewards"),
    [form, setForm] = useState({
      title: "",
      description: "",
      provider_name: "Демо-партнёр",
      price: 25,
    }),
    [codes, setCodes] = useState<Record<string, string>>({});
  return (
    <Page title="Управление наградами">
      <details className="panel">
        <summary>Добавить тестовую награду</summary>
        {Object.entries(form).map(([k, v]) => (
          <label key={k}>
            {
              {
                title: "Название",
                description: "Описание",
                provider_name: "Поставщик",
                price: "Стоимость",
              }[k]
            }
            <input
              value={v}
              type={k === "price" ? "number" : "text"}
              onChange={(e) =>
                setForm({
                  ...form,
                  [k]: k === "price" ? Number(e.target.value) : e.target.value,
                })
              }
            />
          </label>
        ))}
        <Action run={() => api("/moderator/rewards", "POST", form)}>
          Создать
        </Action>
      </details>
      {data.data?.items.map((r: Data) => (
        <section className="panel" key={r.id}>
          <h3>
            {r.title} · {r.price} баллов
          </h3>
          <p>
            Доступно {r.available} · {r.active ? "Активна" : "В архиве"}
          </p>
          <label>
            Тестовые коды, по одному в строке
            <textarea
              value={codes[r.id] || ""}
              onChange={(e) => setCodes({ ...codes, [r.id]: e.target.value })}
            />
          </label>
          <div className="row">
            <Action
              run={async () => {
                await api(`/moderator/rewards/${r.id}/inventory`, "POST", {
                  codes: (codes[r.id] || "").split("\n").filter(Boolean),
                });
                setCodes({ ...codes, [r.id]: "" });
              }}
            >
              Добавить коды
            </Action>
            <Action
              className="button secondary"
              run={() =>
                api(`/moderator/rewards/${r.id}`, "PATCH", {
                  ...r,
                  active: !r.active,
                  expected_version: r.version,
                })
              }
            >
              {r.active ? "Архивировать" : "Активировать"}
            </Action>
          </div>
        </section>
      ))}
    </Page>
  );
}
function App() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    refresh().finally(() => setReady(true));
  }, []);
  if (!ready) return <Loading />;
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/app" element={<Shell role="resident" />}>
          <Route index element={<Dashboard />} />
          <Route path="tasks" element={<TaskList />} />
          <Route path="tasks/:id" element={<TaskDetail />} />
          <Route path="participations/:id" element={<ParticipationView />} />
          <Route path="my-tasks" element={<MyTasks />} />
          <Route path="wallet" element={<WalletPage />} />
          <Route path="rewards" element={<Rewards />} />
          <Route path="rewards/:id" element={<RewardDetail />} />
          <Route path="my-rewards" element={<MyRewards />} />
          <Route path="profile" element={<Profile />} />
        </Route>
        <Route path="/organizer" element={<Shell role="organizer" />}>
          <Route index element={<StaffHome />} />
          <Route path="tasks" element={<TaskList staff />} />
          <Route path="tasks/new" element={<TaskEditor />} />
          <Route path="tasks/:id" element={<TaskDetail staff />} />
          <Route path="tasks/:id/edit" element={<TaskEditor />} />
          <Route path="tasks/:id/codes" element={<Codes />} />
          <Route path="reports" element={<ReportList />} />
          <Route path="reports/:id" element={<ParticipationView staff />} />
          <Route path="analytics" element={<Analytics />} />
        </Route>
        <Route path="/moderator" element={<Shell role="moderator" />}>
          <Route index element={<StaffHome />} />
          <Route path="tasks" element={<TaskList staff />} />
          <Route path="tasks/:id" element={<TaskDetail staff />} />
          <Route path="exceptions" element={<ReportList exception />} />
          <Route
            path="exceptions/:id"
            element={<ParticipationView staff exception />}
          />
          <Route path="analytics" element={<Analytics />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="rewards" element={<ManageRewards />} />
        </Route>
        <Route path="*" element={<Navigate to="/app" />} />
      </Routes>
    </BrowserRouter>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={queryClient}>
    <App />
  </QueryClientProvider>,
);
