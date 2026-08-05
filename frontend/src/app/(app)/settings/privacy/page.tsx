"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { getMyPrivacySettings, updateMyPrivacySettings } from "@/lib/api/users";
import { Switch } from "@/components/ui/Switch";
import { toast } from "@/components/ui/Toast";
import type { components } from "@/types/api.gen";

type PrivacySettings = components["schemas"]["PrivacySettings"];
type VisibilityOption = "everyone" | "contacts" | "nobody";
type MessagePermission = "allow" | "block" | "request";

const VISIBILITY_OPTIONS: { value: VisibilityOption; label: string }[] = [
  { value: "everyone", label: "Everyone" },
  { value: "contacts", label: "My contacts" },
  { value: "nobody", label: "Nobody" },
];

const GROUP_OPTIONS: { value: VisibilityOption; label: string }[] = [
  { value: "everyone", label: "Everyone" },
  { value: "contacts", label: "My contacts" },
  { value: "nobody", label: "Nobody" },
];

const MESSAGE_OPTIONS: { value: MessagePermission; label: string }[] = [
  { value: "allow", label: "Allow" },
  { value: "request", label: "Require approval" },
  { value: "block", label: "Block" },
];

export default function PrivacySettingsPage() {
  const { data: settings, isLoading } = useQuery({
    queryKey: ["settings", "privacy"],
    queryFn: getMyPrivacySettings,
  });

  const updateMutation = useMutation({
    mutationFn: (patch: Partial<PrivacySettings>) =>
      updateMyPrivacySettings(patch),
    onSuccess: () => toast.success("Privacy settings saved"),
    onError: () => toast.error("Failed to save privacy settings"),
  });

  if (isLoading || !settings) {
    return <div className="text-sm text-text-secondary">Loading…</div>;
  }

  return (
    <div className="max-w-xl space-y-8">
      <h2 className="text-xl font-semibold text-text-primary">Privacy</h2>

      <section aria-labelledby="visibility-heading">
        <h3
          id="visibility-heading"
          className="mb-4 text-base font-semibold text-text-primary"
        >
          Who can see my…
        </h3>
        <div className="space-y-6 rounded-panel bg-bg-panel p-4">
          <VisibilityField
            label="Last seen"
            value={settings.last_seen_visibility as VisibilityOption}
            options={VISIBILITY_OPTIONS}
            onChange={(v) =>
              updateMutation.mutate({
                last_seen_visibility: v as VisibilityOption,
              })
            }
          />
          <VisibilityField
            label="Profile photo"
            value={settings.profile_photo_visibility as VisibilityOption}
            options={VISIBILITY_OPTIONS}
            onChange={(v) =>
              updateMutation.mutate({
                profile_photo_visibility: v as VisibilityOption,
              })
            }
          />
          <VisibilityField
            label="About"
            value={settings.about_visibility as VisibilityOption}
            options={VISIBILITY_OPTIONS}
            onChange={(v) =>
              updateMutation.mutate({ about_visibility: v as VisibilityOption })
            }
          />
          <VisibilityField
            label="Who can add me to groups"
            value={settings.groups_add_permission as VisibilityOption}
            options={GROUP_OPTIONS}
            onChange={(v) =>
              updateMutation.mutate({
                groups_add_permission: v as VisibilityOption,
              })
            }
          />
        </div>
      </section>

      <section aria-labelledby="messages-heading">
        <h3
          id="messages-heading"
          className="mb-4 text-base font-semibold text-text-primary"
        >
          Messages from strangers
        </h3>
        <div className="rounded-panel bg-bg-panel p-4">
          <VisibilityField
            label="Allow messages from non-contacts"
            value={settings.message_from_strangers as MessagePermission}
            options={MESSAGE_OPTIONS}
            onChange={(v) =>
              updateMutation.mutate({
                message_from_strangers: v as MessagePermission,
              })
            }
          />
        </div>
      </section>

      <section aria-labelledby="toggles-heading">
        <h3
          id="toggles-heading"
          className="mb-4 text-base font-semibold text-text-primary"
        >
          Activity indicators
        </h3>
        <div className="space-y-4 rounded-panel bg-bg-panel p-4">
          <SwitchField
            label="Read receipts"
            description="Let others know when you've read their messages."
            checked={settings.read_receipts_enabled}
            onChange={(v) =>
              updateMutation.mutate({ read_receipts_enabled: v })
            }
          />
          <SwitchField
            label="Typing indicators"
            description="Let others know when you're typing."
            checked={settings.typing_indicators_enabled}
            onChange={(v) =>
              updateMutation.mutate({ typing_indicators_enabled: v })
            }
          />
          <SwitchField
            label="Show online status"
            description="Let contacts see when you're online."
            checked={settings.online_status_visible}
            onChange={(v) =>
              updateMutation.mutate({ online_status_visible: v })
            }
          />
        </div>
      </section>
    </div>
  );
}

function VisibilityField({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (v: string) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="text-sm text-text-primary">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={`${label} setting`}
        className="rounded-panel border border-border bg-bg-app px-2 py-1.5 text-sm text-text-primary focus:border-primary focus:outline-none"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

function SwitchField({
  label,
  description,
  checked,
  onChange,
}: {
  label: string;
  description: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  const id = `switch-${label.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <div className="flex items-center justify-between gap-4">
      <div>
        <label htmlFor={id} className="text-sm font-medium text-text-primary">
          {label}
        </label>
        <p className="text-xs text-text-secondary">{description}</p>
      </div>
      <Switch
        id={id}
        checked={checked}
        onCheckedChange={onChange}
        label={label}
      />
    </div>
  );
}
