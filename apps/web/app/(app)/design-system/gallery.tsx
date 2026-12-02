"use client";

import { Bell, Plus } from "lucide-react";
import { useState } from "react";

import { Device } from "@/components/device/device";
import {
  Fader,
  IndicatorLamp,
  KeySwitch,
  LcdMeter,
  SevenSegment,
  TowerLight,
} from "@/components/device/peripherals";
import {
  EmergencyStop,
  PushButton,
  RockerSwitch,
  SelectorSwitch,
  ToggleLever,
} from "@/components/device/switches";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  IconButton,
  Input,
  Panel,
  Select,
  Skeleton,
  Spinner,
  StatusIndicator,
  TableShell,
  Tabs,
  Toggle,
  Tooltip,
  useToast,
} from "@/components/ui";

const SWATCHES = [
  ["shell-bg", "bg-shell-bg"],
  ["shell-surface", "bg-shell-surface"],
  ["shell-elevated", "bg-shell-elevated"],
  ["panel-surface", "bg-panel-surface"],
  ["panel-sunken", "bg-panel-sunken"],
  ["primary", "bg-primary"],
  ["secondary", "bg-secondary"],
  ["success", "bg-success"],
  ["warning", "bg-warning"],
  ["danger", "bg-danger"],
  ["info", "bg-info"],
  ["idle", "bg-idle"],
] as const;

export function ComponentGallery() {
  const [tab, setTab] = useState("buttons");
  const [toggle, setToggle] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const { notify } = useToast();

  return (
    <div className="flex flex-col gap-4">
      <Panel title="Colour tokens">
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
          {SWATCHES.map(([name, cls]) => (
            <li key={name} className="text-xs">
              <span
                className={`block h-10 rounded-[var(--radius-sm)] border border-panel-border ${cls}`}
              />
              <span className="mt-1 block font-mono text-panel-muted">{name}</span>
            </li>
          ))}
        </ul>
      </Panel>

      <MachineSwitches />
      <Peripherals />
      <Panel title="Components">
        <Tabs
          label="Component groups"
          value={tab}
          onValueChange={setTab}
          items={[
            {
              id: "buttons",
              label: "Buttons",
              content: (
                <div className="flex flex-wrap items-center gap-2">
                  <Button>Primary</Button>
                  <Button variant="secondary">Secondary</Button>
                  <Button variant="ghost">Ghost</Button>
                  <Button variant="danger">Danger</Button>
                  <Button variant="success">Success</Button>
                  <Button loading>Saving</Button>
                  <Button disabledReason="Example: unavailable until Phase 7">
                    Disabled with reason
                  </Button>
                  <Button leadingIcon={<Plus size={15} aria-hidden="true" />} size="sm">
                    Small
                  </Button>
                  <Tooltip content="Icon buttons always carry an accessible label">
                    <IconButton tone="panel" label="Notifications" icon={<Bell size={18} />} />
                  </Tooltip>
                </div>
              ),
            },
            {
              id: "forms",
              label: "Forms",
              content: (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Input
                    label="Business name"
                    placeholder="Acme Pvt Ltd"
                    hint="Shown to callers in disclosures."
                  />
                  <Input
                    label="Email"
                    defaultValue="not-an-email"
                    error="Enter a valid email address."
                  />
                  <Select
                    label="Language"
                    options={[
                      { value: "en", label: "English" },
                      { value: "hi", label: "Hindi" },
                    ]}
                  />
                  <div className="flex flex-col gap-3 pt-6">
                    <Checkbox label="I confirm consent records exist" />
                    <Toggle
                      label="Enable example setting"
                      checked={toggle}
                      onCheckedChange={setToggle}
                    />
                  </div>
                </div>
              ),
            },
            {
              id: "status",
              label: "Status",
              content: (
                <div className="flex flex-col gap-4">
                  <div className="flex flex-wrap gap-2">
                    {(
                      [
                        "neutral",
                        "info",
                        "success",
                        "warning",
                        "danger",
                        "planned",
                        "demo",
                      ] as const
                    ).map((t) => (
                      <Badge key={t} tone={t}>
                        {t}
                      </Badge>
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-5 text-sm">
                    {(
                      ["online", "degraded", "offline", "idle", "checking", "planned"] as const
                    ).map((s) => (
                      <StatusIndicator key={s} state={s} />
                    ))}
                  </div>
                  <div className="flex items-center gap-4">
                    <Spinner />
                    <Skeleton className="h-4 w-40" />
                    <Skeleton className="h-4 w-24" />
                  </div>
                </div>
              ),
            },
            {
              id: "feedback",
              label: "Feedback",
              content: (
                <div className="flex flex-col gap-4">
                  <div className="flex flex-wrap gap-2">
                    <Button variant="secondary" onClick={() => setDialogOpen(true)}>
                      Open dialog
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        notify({
                          title: "Saved",
                          description: "Example toast notification.",
                          tone: "success",
                        })
                      }
                    >
                      Show toast
                    </Button>
                  </div>
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="rounded-[var(--radius-md)] border border-panel-border">
                      <EmptyState
                        title="No leads yet"
                        description="Empty states explain what is missing and what to do next."
                      />
                    </div>
                    <div className="rounded-[var(--radius-md)] border border-panel-border">
                      <ErrorState
                        description="Error states give a safe message and a request ID."
                        requestId="3f2a9c0d1b7e4c55"
                        onRetry={() => undefined}
                      />
                    </div>
                  </div>
                </div>
              ),
            },
            {
              id: "table",
              label: "Table",
              content: (
                <TableShell
                  caption="Example table"
                  columns={[
                    { key: "name", header: "Name" },
                    { key: "stage", header: "Stage" },
                    { key: "updated", header: "Updated", align: "right" },
                  ]}
                  isEmpty
                  empty={
                    <EmptyState
                      compact
                      title="No rows"
                      description="Tables render an explicit empty state."
                    />
                  }
                />
              ),
            },
          ]}
        />
      </Panel>

      <Dialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        title="Example dialog"
        description="Native modal dialog: focus is trapped and Escape closes it."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDialogOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => setDialogOpen(false)}>Confirm</Button>
          </>
        }
      >
        Dialogs confirm consequential actions such as launching a campaign.
      </Dialog>
    </div>
  );
}

/** Gold machine-panel switches (live: each one changes real state here). */
function MachineSwitches() {
  const [lever, setLever] = useState(true);
  const [rocker, setRocker] = useState(false);
  const [mode, setMode] = useState("manual");
  const [latched, setLatched] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [slide, setSlide] = useState(true);
  return (
    <Device title="Machine switches" subtitle="Polished gold, real state, keyboard accessible">
      <div className="flex flex-wrap items-end gap-8">
        <ToggleLever label="Toggle switch" checked={lever} onCheckedChange={setLever} />
        <RockerSwitch label="Rocker switch" checked={rocker} onCheckedChange={setRocker} />
        <div className="flex flex-col items-center gap-1">
          <Toggle label="Slide switch" tone="shell" checked={slide} onCheckedChange={setSlide} />
        </div>
        <PushButton
          label="Push button"
          caption
          color="green"
          pressed={latched}
          onPress={() => setLatched((v) => !v)}
        />
        <SelectorSwitch
          label="Selector switch"
          value={mode}
          onChange={setMode}
          options={[
            { value: "off", label: "Off" },
            { value: "manual", label: "Manual" },
            { value: "auto", label: "Auto" },
          ]}
        />
        <EmergencyStop
          label="Emergency stop"
          engaged={stopped}
          onPress={() => setStopped((v) => !v)}
        />
      </div>
    </Device>
  );
}

/** Panel peripherals (display real values passed in; controls change real state here). */
function Peripherals() {
  const [level, setLevel] = useState(60);
  const [armed, setArmed] = useState(false);
  return (
    <Device title="Panel peripherals" subtitle="Indicators, displays and safety controls">
      <div className="flex flex-wrap items-end gap-8">
        <IndicatorLamp color="red" on label="Alarm" />
        <IndicatorLamp color="green" on label="Running" />
        <IndicatorLamp color="amber" on={false} label="Warning" />
        <IndicatorLamp color="blue" on label="Info" />
        <TowerLight label="Tower light" green amber={armed} red={false} />
        <SevenSegment label="7-segment" value={level} unit="%" digits={4} />
        <LcdMeter
          label="LCD meter"
          value={level * 2}
          unit="calls"
          sub="demo value from the fader"
        />
        <Fader
          label="Fader"
          value={level}
          min={0}
          max={100}
          onChange={setLevel}
          format={(v) => `${v}%`}
        />
        <KeySwitch label="Key switch" armed={armed} onArmedChange={setArmed} />
      </div>
    </Device>
  );
}
