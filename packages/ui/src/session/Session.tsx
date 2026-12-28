import { ApiError, onApiError } from "@mrp/api-client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Modal, Typography } from "antd";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { Navigate, useLocation } from "react-router";

import { ErrorPanel, Loading } from "../errors/ErrorPanel";
import { useUiT } from "../i18n/messages";
import { announceSessionChange, onSessionChange, page } from "./page";

const ME = ["me"];
const MeContext = createContext<unknown>(undefined);

/** Who is signed in; inside `<Session>` only. */
export const useMe = <M,>() => useContext(MeContext) as M;

/** Reads again who is signed in and what they may do. */
export function useRefreshMe() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: ME });
}

export interface SessionProps<M> {
  fetchMe: () => Promise<M>;
  /** Tells two people apart. */
  idOf: (me: M) => string;
  /** Once, when a person arrives, before anything is shown. */
  onArrive?: (me: M) => void;
  /** The form of the dialog after the session has ended; calls `done` after signing in. */
  signInForm: (done: () => Promise<void>) => ReactNode;
  children: ReactNode;
}

/** Everything that needs a signed-in person. Without one it leads to the sign-in page; when the
 * session ends later, the page stays and a dialog asks to sign in again (FR-COM-16, 19). */
export function Session<M>({ fetchMe, idOf, onArrive, signInForm, children }: SessionProps<M>) {
  const location = useLocation();
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ME,
    queryFn: async () => {
      const me = await fetchMe();
      const now = { me, id: idOf(me) };
      const before = queryClient.getQueryData<typeof now>(ME);
      if (!before) onArrive?.(me);
      else if (before.id !== now.id) {
        // Nothing of the person before may stay, not even unsaved input (AC-COM-23).
        page.go("/");
        return before;
      }
      return now;
    },
  });
  const { refetch } = query;
  const readMe = useCallback(() => refetch({ throwOnError: true }), [refetch]);

  if (query.data)
    return (
      <MeContext.Provider value={query.data.me}>
        <Watch readMe={readMe} signInForm={signInForm} />
        {children}
      </MeContext.Provider>
    );
  if (query.error instanceof ApiError && query.error.status === 401) {
    const next = location.pathname + location.search;
    return (
      <Navigate
        replace
        to={next === "/" ? "/sign-in" : `/sign-in?next=${encodeURIComponent(next)}`}
      />
    );
  }
  if (query.error)
    return (
      <ErrorPanel error={query.error} retry={() => void refetch()} busy={query.isFetching} />
    );
  return <Loading />;
}

/** Keeps the page and the browser's session together. */
function Watch(props: {
  readMe: () => Promise<unknown>;
  signInForm: (done: () => Promise<void>) => ReactNode;
}) {
  const { readMe, signInForm } = props;
  const t = useUiT();
  const queryClient = useQueryClient();
  const [ended, setEnded] = useState(false);

  const compare = useCallback(async () => {
    await readMe(); // leaves the page when it is another person
    if (page.leaving || !ended) return;
    setEnded(false);
    await queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== ME[0] });
  }, [readMe, ended, queryClient]);

  useEffect(
    () =>
      onApiError((error) => {
        if (error.code === "not_signed_in") setEnded(true);
        // the role changed or the company is closed: menu and buttons follow (AC-COM-21)
        else if (error.code === "forbidden" || error.code === "not_found")
          void queryClient.invalidateQueries({ queryKey: ME });
      }),
    [queryClient],
  );

  // The tabs of a browser share one session: another tab may have signed out or in as somebody
  // else. A failure to ask changes nothing; an ended session is heard of above.
  useEffect(() => {
    const check = () => void compare().catch(() => {});
    const whenVisible = () => document.visibilityState === "visible" && check();
    const stop = onSessionChange(check);
    document.addEventListener("visibilitychange", whenVisible);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", whenVisible);
    };
  }, [compare]);

  return (
    <Modal
      open={ended}
      title={t("sessionEnded")}
      closable={false}
      maskClosable={false}
      keyboard={false}
      footer={null}
      destroyOnHidden
      width={420}
      zIndex={2000}
      styles={{ mask: { backdropFilter: "blur(8px)" } }}
    >
      <Typography.Paragraph type="secondary">{t("sessionEndedHint")}</Typography.Paragraph>
      {signInForm(async () => {
        await compare();
        announceSessionChange();
      })}
    </Modal>
  );
}

/** `location.state` of the link in the menu: only there somebody has chosen to sign out. */
export const SIGN_OUT = "sign-out";

/** Ends the session, then forgets everything. A route, so that unsaved changes are asked about
 * before (FR-COM-07). A link from elsewhere signs nobody out. */
export function SignOutPage({ signOut }: { signOut: () => Promise<unknown> }) {
  return useLocation().state === SIGN_OUT ? (
    <SigningOut signOut={signOut} />
  ) : (
    <Navigate replace to="/" />
  );
}

function SigningOut({ signOut }: { signOut: () => Promise<unknown> }) {
  const [error, setError] = useState<unknown>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    signOut().then(
      () => {
        if (!current) return;
        announceSessionChange();
        page.replace("/sign-in");
      },
      (thrown: unknown) => current && setError(thrown),
    );
    return () => void (current = false);
  }, [signOut, attempt]);
  if (!error) return <Loading />;
  const retry = () => {
    setError(undefined);
    setAttempt(attempt + 1);
  };
  return <ErrorPanel error={error} retry={retry} />;
}
