import type { Metadata } from "next";
import { GroupJoinClient } from "./GroupJoinClient";

interface JoinPageProps {
  params: { token: string };
}

export const metadata: Metadata = { title: "Join Group — Samvad" };

/**
 * Server Component wrapper so the token is available without client-side params.
 * The actual joining logic is in the Client Component below.
 */
export default function JoinGroupPage({ params }: JoinPageProps) {
  return <GroupJoinClient token={params.token} />;
}
