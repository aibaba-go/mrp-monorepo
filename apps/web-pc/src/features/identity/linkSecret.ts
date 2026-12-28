import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";

const secretIn = (hash: string) => new URLSearchParams(hash.slice(1)).get("token");

/** The secret of the opened link. It is taken out of the address at once and kept in memory only
 * (FR-IAM-16): after a reload the link has to be opened again. */
export function useLinkSecret(): string | null {
  const { hash, pathname } = useLocation();
  const navigate = useNavigate();
  const found = secretIn(hash);
  const [secret, setSecret] = useState(found);
  if (found && found !== secret) setSecret(found); // another link was opened in this tab
  useEffect(() => {
    if (hash) void navigate(pathname, { replace: true });
  }, [hash, pathname, navigate]);
  return secret;
}
