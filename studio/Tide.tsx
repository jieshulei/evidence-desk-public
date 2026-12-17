import {
  useLayoutEffect,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import {
  Sun,
  Moon,
  ScanLine,
  Table2,
  Camera,
  BookOpenCheck,
  ArrowUpRight,
} from "lucide-react";

const key = "specguard-theme";
const root = document.documentElement;
try {
  if (localStorage.getItem(key) === "dark") root.dataset.theme = "dark";
} catch {
  /* Storage is optional in private tabs and offline files. */
}

function subscribe(update: () => void) {
  window.addEventListener(key, update);
  return () => window.removeEventListener(key, update);
}
export function ThemeButton() {
  const dark = useSyncExternalStore(
    subscribe,
    () => root.dataset.theme === "dark",
  );
  const label = dark ? "切换浅色模式" : "切换深色模式";
  function toggle() {
    const next = dark ? "light" : "dark";
    root.dataset.theme = next;
    window.dispatchEvent(new Event(key));
    try {
      localStorage.setItem(key, next);
    } catch {
      /* In-memory theme remains available. */
    }
  }
  return (
    <button
      className="themeBtn"
      onClick={toggle}
      title={label}
      aria-label={label}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}

export function Rail({
  view,
  children,
}: {
  view: "catalog" | "study";
  children: ReactNode;
}) {
  const study = view === "study";
  return (
    <aside className="rail">
      <div className="railTop">
        <div className="brand">
          <span>
            <ScanLine />
          </span>
          SpecGuard
        </div>
        <ThemeButton />
      </div>
      <nav aria-label="工作台">
        <div className="routeList">
          <a
            href="#catalog"
            className={study ? "home" : ""}
            aria-current={!study ? "page" : undefined}
          >
            <Table2 />
            规格核查
          </a>
          <a href="#camera">
            <Camera />
            相机海报
          </a>
          <a
            href="#study"
            className={study ? "" : "studyLink"}
            aria-current={study ? "page" : undefined}
          >
            <BookOpenCheck />
            手册试判
          </a>
        </div>
        <div className="railLabel">{study ? "真实案例" : "样例与数据"}</div>
        <div className="sampleList">{children}</div>
      </nav>
      <a
        className="railFoot"
        href="https://github.com/jieshulei/evidence-desk-public"
        target="_blank"
        rel="noreferrer"
      >
        GitHub 项目源码 <ArrowUpRight />
      </a>
    </aside>
  );
}

export function SheetDialog({
  label,
  dismiss,
  children,
}: {
  label: string;
  dismiss: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    const closeOnRoute = () => dialog.close();
    window.addEventListener("hashchange", closeOnRoute);
    return () => {
      window.removeEventListener("hashchange", closeOnRoute);
      dialog.close();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className="sheetDialog"
      aria-label={label}
      onCancel={dismiss}
      onClose={dismiss}
    >
      {children}
    </dialog>
  );
}
