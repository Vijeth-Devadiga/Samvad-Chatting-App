import { http, HttpResponse } from "msw";

const API = "http://localhost:8000/api/v1";

// ---------------------------------------------------------------------------
// Fixture data
// ---------------------------------------------------------------------------
const ME_USER = {
  id: "11111111-0000-0000-0000-000000000001",
  full_name: "Vijeth Dev",
  username: "vijeth",
  about: "Building Samvad",
  avatar_url: null,
  avatar_thumb_url: null,
  phone_verified: true,
  date_joined: "2024-01-01T00:00:00Z",
  last_seen: null,
  is_online: true,
  is_blocked_by_me: false,
  has_blocked_me: false,
};

const OTHER_USER = {
  id: "22222222-0000-0000-0000-000000000002",
  full_name: "Priya S",
  username: "priya_s",
  about: "Hey there!",
  avatar_url: null,
  avatar_thumb_url: null,
  phone_verified: true,
  date_joined: "2024-01-10T00:00:00Z",
  last_seen: new Date(Date.now() - 10 * 60_000).toISOString(),
  is_online: false,
  is_blocked_by_me: false,
  has_blocked_me: false,
};

const CONVERSATIONS = [
  {
    id: "aaaa0001-0000-0000-0000-000000000001",
    type: "private",
    display_name: "Priya S",
    avatar_url: null,
    avatar_thumb_url: null,
    other_user: OTHER_USER,
    last_message: {
      id: "msg-0001",
      type: "text",
      preview_text: "Hey, how's it going?",
      sender_id: OTHER_USER.id,
      created_at: new Date(Date.now() - 3 * 60_000).toISOString(),
      delivery_status: null,
    },
    unread_count: 2,
    is_muted: false,
    muted_until: null,
    is_archived: false,
    is_pinned: false,
    notification_level: "all",
    disappearing_ttl_seconds: null,
    updated_at: new Date(Date.now() - 3 * 60_000).toISOString(),
  },
  {
    id: "aaaa0002-0000-0000-0000-000000000002",
    type: "group",
    display_name: "Namma Auto Dev",
    avatar_url: null,
    avatar_thumb_url: null,
    last_message: {
      id: "msg-0002",
      type: "text",
      preview_text: "PR is merged ✓",
      sender_id: ME_USER.id,
      created_at: new Date(Date.now() - 25 * 60_000).toISOString(),
      delivery_status: "read",
    },
    unread_count: 0,
    is_muted: false,
    muted_until: null,
    is_archived: false,
    is_pinned: true,
    notification_level: "mentions",
    disappearing_ttl_seconds: null,
    updated_at: new Date(Date.now() - 25 * 60_000).toISOString(),
  },
];

const MESSAGES_PAGE_1 = [
  {
    id: "msg-0001",
    conversation_id: "aaaa0001-0000-0000-0000-000000000001",
    sender: {
      id: OTHER_USER.id,
      full_name: OTHER_USER.full_name,
      avatar_thumb_url: null,
    },
    type: "text",
    content: "Hey, how's it going?",
    delivery_status: null,
    is_edited: false,
    is_deleted: false,
    is_forwarded: false,
    reactions: [],
    reply_to: null,
    media: null,
    metadata: null,
    lamport_clock: 2,
    created_at: new Date(Date.now() - 3 * 60_000).toISOString(),
    client_timestamp: new Date(Date.now() - 3 * 60_000).toISOString(),
    expires_at: null,
  },
  {
    id: "msg-0000",
    conversation_id: "aaaa0001-0000-0000-0000-000000000001",
    sender: {
      id: ME_USER.id,
      full_name: ME_USER.full_name,
      avatar_thumb_url: null,
    },
    type: "text",
    content: "Hey Priya! Working on Samvad. You?",
    delivery_status: "read",
    is_edited: false,
    is_deleted: false,
    is_forwarded: false,
    reactions: [],
    reply_to: null,
    media: null,
    metadata: null,
    lamport_clock: 1,
    created_at: new Date(Date.now() - 10 * 60_000).toISOString(),
    client_timestamp: new Date(Date.now() - 10 * 60_000).toISOString(),
    expires_at: null,
  },
];

// ---------------------------------------------------------------------------
// Handlers
// ---------------------------------------------------------------------------
export const handlers = [
  // Users / profile
  http.get(`${API}/users/me`, () => HttpResponse.json(ME_USER)),
  http.patch(`${API}/users/me`, async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({ ...ME_USER, ...body });
  }),
  http.get(`${API}/users/me/privacy`, () =>
    HttpResponse.json({
      last_seen_visibility: "contacts",
      profile_photo_visibility: "contacts",
      about_visibility: "everyone",
      read_receipts_enabled: true,
      typing_indicators_enabled: true,
      online_status_visible: true,
      groups_add_permission: "contacts",
      message_from_strangers: "allow",
    }),
  ),
  http.patch(`${API}/users/me/privacy`, async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      last_seen_visibility: "contacts",
      profile_photo_visibility: "contacts",
      about_visibility: "everyone",
      read_receipts_enabled: true,
      typing_indicators_enabled: true,
      online_status_visible: true,
      groups_add_permission: "contacts",
      message_from_strangers: "allow",
      ...body,
    });
  }),
  http.get(`${API}/users/:id`, () => HttpResponse.json(OTHER_USER)),

  // Auth
  http.post(`${API}/auth/register`, () =>
    HttpResponse.json({
      request_id: "req-0001-0000-0000-0000-000000000001",
      expires_in_seconds: 600,
      message: "OTP sent",
    }),
  ),
  http.post(`${API}/auth/login`, () =>
    HttpResponse.json({
      request_id: "req-0002-0000-0000-0000-000000000002",
      expires_in_seconds: 600,
      message: "OTP sent",
    }),
  ),
  http.post(`${API}/auth/verify-otp`, () =>
    HttpResponse.json({
      access_token: "mock-access-token-12345",
      expires_in: 900,
      token_type: "Bearer",
      user: ME_USER,
    }),
  ),
  http.post(`${API}/auth/token/refresh`, () =>
    HttpResponse.json({
      access_token: "mock-access-token-refreshed",
      expires_in: 900,
      token_type: "Bearer",
    }),
  ),
  http.post(
    `${API}/auth/logout`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.get(`${API}/auth/sessions`, () =>
    HttpResponse.json({
      sessions: [
        {
          id: "sess-0001",
          device_name: "Chrome on Linux",
          device_type: "web",
          last_seen: new Date().toISOString(),
          created_at: "2024-01-15T10:00:00Z",
          is_current: true,
          ip_country: "IN",
        },
      ],
    }),
  ),

  // BFF bootstrap
  http.post("/api/auth/bootstrap", () =>
    HttpResponse.json({
      access_token: "mock-access-token-bootstrap",
      expires_in: 900,
      token_type: "Bearer",
      user: ME_USER,
    }),
  ),

  // Conversations
  http.get(`${API}/conversations`, () =>
    HttpResponse.json({
      items: CONVERSATIONS,
      meta: { next_cursor: null, has_more: false, count: CONVERSATIONS.length },
    }),
  ),
  http.post(`${API}/conversations`, () => HttpResponse.json(CONVERSATIONS[0])),
  http.get(`${API}/conversations/:id`, ({ params }) =>
    HttpResponse.json(
      CONVERSATIONS.find((c) => c.id === params.id) ?? CONVERSATIONS[0],
    ),
  ),
  http.get(`${API}/conversations/:id/messages`, () =>
    HttpResponse.json({
      items: MESSAGES_PAGE_1,
      meta: {
        next_cursor: null,
        has_more: false,
        count: MESSAGES_PAGE_1.length,
      },
    }),
  ),
  http.post(
    `${API}/conversations/:id/messages`,
    async ({ request, params }) => {
      const body = (await request.json()) as {
        content?: string;
        type: string;
        idempotency_key: string;
        client_timestamp: string;
      };
      return HttpResponse.json({
        id: `msg-${Date.now()}`,
        conversation_id: params.id,
        sender: {
          id: ME_USER.id,
          full_name: ME_USER.full_name,
          avatar_thumb_url: null,
        },
        type: body.type,
        content: body.content ?? null,
        delivery_status: "sent",
        is_edited: false,
        is_deleted: false,
        is_forwarded: false,
        reactions: [],
        reply_to: null,
        media: null,
        metadata: null,
        lamport_clock: Date.now(),
        created_at: new Date().toISOString(),
        client_timestamp: body.client_timestamp,
        expires_at: null,
      });
    },
  ),
  http.patch(
    `${API}/conversations/:id/messages/:msg_id`,
    async ({ request, params }) => {
      const body = (await request.json()) as { content: string };
      return HttpResponse.json({
        id: params.msg_id,
        conversation_id: params.id,
        sender: {
          id: ME_USER.id,
          full_name: ME_USER.full_name,
          avatar_thumb_url: null,
        },
        type: "text",
        content: body.content,
        delivery_status: "sent",
        is_edited: true,
        is_deleted: false,
        is_forwarded: false,
        reactions: [],
        reply_to: null,
        media: null,
        metadata: null,
        lamport_clock: Date.now(),
        created_at: new Date().toISOString(),
        client_timestamp: new Date().toISOString(),
        expires_at: null,
      });
    },
  ),
  http.delete(
    `${API}/conversations/:id/messages/:msg_id`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.post(`${API}/conversations/:id/messages/:msg_id/react`, () =>
    HttpResponse.json({
      message_id: "msg-0001",
      reactions: [{ emoji: "👍", count: 1, reacted_by_me: true }],
    }),
  ),
  http.delete(
    `${API}/conversations/:id/messages/:msg_id/react`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.post(`${API}/conversations/:id/messages/:msg_id/pin`, () =>
    HttpResponse.json({ message_id: "msg-0001", conversation_id: "aaaa0001" }),
  ),
  http.delete(
    `${API}/conversations/:id/messages/:msg_id/pin`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.patch(
    `${API}/conversations/:id/membership`,
    async ({ request, params }) => {
      const body = (await request.json()) as Record<string, unknown>;
      return HttpResponse.json({
        conversation_id: params.id,
        ...body,
      });
    },
  ),
  http.get(`${API}/conversations/:id/pinned`, () =>
    HttpResponse.json({
      items: [],
      meta: { next_cursor: null, has_more: false, count: 0 },
    }),
  ),
  http.get(`${API}/conversations/:id/media`, () =>
    HttpResponse.json({
      items: [],
      meta: { next_cursor: null, has_more: false, count: 0 },
    }),
  ),
  http.post(
    `${API}/conversations/:id/read`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.get(`${API}/conversations/:id/search`, () =>
    HttpResponse.json({
      items: [],
      meta: { next_cursor: null, has_more: false, count: 0 },
    }),
  ),

  // Contacts
  http.get(`${API}/contacts`, () =>
    HttpResponse.json({
      items: [
        {
          id: "contact-0001",
          user: OTHER_USER,
          nickname: null,
          created_at: "2024-01-15T00:00:00Z",
        },
      ],
      meta: { next_cursor: null, has_more: false, count: 1 },
    }),
  ),
  http.patch(`${API}/contacts/:contact_user_id`, async ({ request }) => {
    const body = (await request.json()) as { nickname: string | null };
    return HttpResponse.json({ nickname: body.nickname });
  }),
  http.delete(
    `${API}/contacts/:contact_user_id`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.post(`${API}/contacts/discover`, async ({ request }) => {
    const body = (await request.json()) as { identifier: string };
    if (body.identifier === "+14155559999") {
      return HttpResponse.json({ user: OTHER_USER });
    }
    return new HttpResponse(null, { status: 404 });
  }),
  http.get(`${API}/contacts/blocked`, () =>
    HttpResponse.json({
      items: [],
      meta: { next_cursor: null, has_more: false, count: 0 },
    }),
  ),
  http.post(
    `${API}/contacts/block`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.delete(
    `${API}/contacts/block/:user_id`,
    () => new HttpResponse(null, { status: 204 }),
  ),

  // Groups
  http.post(`${API}/groups`, async ({ request }) => {
    const body = (await request.json()) as { name: string };
    return HttpResponse.json(
      {
        conversation_id: `group-${Date.now()}`,
        name: body.name,
        description: null,
        avatar_url: null,
        avatar_thumb_url: null,
        member_count: 1,
        my_role: "owner",
        created_at: new Date().toISOString(),
        settings: {
          only_admins_can_send: false,
          only_admins_can_edit_info: false,
          join_approval_required: false,
          link_enabled: true,
        },
      },
      { status: 201 },
    );
  }),
  http.get(`${API}/groups/:id`, ({ params }) =>
    HttpResponse.json({
      conversation_id: params.id,
      name: "Namma Auto Dev",
      description: "Backend team group",
      avatar_url: null,
      avatar_thumb_url: null,
      member_count: 3,
      my_role: "owner",
      created_at: "2024-01-01T00:00:00Z",
      settings: {
        only_admins_can_send: false,
        only_admins_can_edit_info: false,
        join_approval_required: false,
        link_enabled: true,
      },
    }),
  ),
  http.get(`${API}/groups/:id/members`, () =>
    HttpResponse.json({
      items: [
        { user: ME_USER, role: "owner", joined_at: "2024-01-01T00:00:00Z" },
        { user: OTHER_USER, role: "member", joined_at: "2024-01-05T00:00:00Z" },
      ],
      meta: { next_cursor: null, has_more: false, count: 2 },
    }),
  ),
  http.get(`${API}/groups/join/:token`, () =>
    HttpResponse.json({ group: { name: "Namma Auto Dev", member_count: 3 } }),
  ),
  http.post(`${API}/groups/join/:token`, () =>
    HttpResponse.json({
      conversation_id: "aaaa0002-0000-0000-0000-000000000002",
    }),
  ),
  http.get(`${API}/groups/:id/invite-link`, () =>
    HttpResponse.json({
      token: "mock-token-abc123",
      url: "https://samvad.example.com/join/mock-token-abc123",
    }),
  ),

  // Media
  http.post(`${API}/media/upload-url`, () =>
    HttpResponse.json({
      media_id: `media-${Date.now()}`,
      upload_url: "https://mock-s3.example.com/upload/placeholder",
      expires_at: new Date(Date.now() + 10 * 60_000).toISOString(),
    }),
  ),
  http.post(`${API}/media/:id/confirm`, ({ params }) =>
    HttpResponse.json({
      id: params.id,
      processing_status: "processing",
      cdn_url: null,
      thumb_url: null,
    }),
  ),

  // Notifications
  http.get(`${API}/notifications`, () =>
    HttpResponse.json({
      items: [],
      meta: { next_cursor: null, has_more: false, count: 0 },
    }),
  ),
  http.post(
    `${API}/notifications/read-all`,
    () => new HttpResponse(null, { status: 204 }),
  ),
  http.post(
    `${API}/notifications/push/subscribe`,
    () => new HttpResponse(null, { status: 201 }),
  ),

  // Search
  http.get(`${API}/search`, () =>
    HttpResponse.json({
      items: [],
      meta: { next_cursor: null, has_more: false, count: 0 },
    }),
  ),

  // Reports
  http.post(`${API}/reports`, () => new HttpResponse(null, { status: 201 })),
];
