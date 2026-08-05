import type { Metadata } from "next";
import { GroupJoinClient } from "./GroupJoinClient";

interface JoinPageProps {
  params: Promise<{ token: string }>;
}

export const metadata: Metadata = { title: "Join Group — Samvad" };

/**
 * Server Component wrapper so the token is available without client-side params.
 * The actual joining logic is in the Client Component below.
 *
 * FIX QA-D35 (post-QA-pass correction, critical): same bug as
 * src/app/(app)/chat/[id]/page.tsx -- `params` was read synchronously,
 * but Next.js 15+ made it a Promise. `params.token` was `undefined` on
 * every visit to a real invite link, so `GroupJoinClient` never received
 * an actual token -- every invite link was broken.
 */
export default async function JoinGroupPage({ params }: JoinPageProps) {
  const { token } = await params;
  return <GroupJoinClient token={token} />;
}
