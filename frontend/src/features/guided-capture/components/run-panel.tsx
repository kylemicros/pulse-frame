import { CalibrationReadout } from "@/features/guided-capture/components/calibration-readout"
import { LiveReadings } from "@/features/guided-capture/components/live-readings"
import { PanelLayout } from "@/features/guided-capture/components/panel-layout"
import { PulseTrace } from "@/features/guided-capture/components/pulse-trace"
import { RunAlerts } from "@/features/guided-capture/components/run-alerts"
import { RunPlanList } from "@/features/guided-capture/components/run-plan-list"
import { RunProgress } from "@/features/guided-capture/components/run-progress"
import { SetupCheckPrompt } from "@/features/guided-capture/components/setup-check-prompt"
import { SetupCheckStatus } from "@/features/guided-capture/components/setup-check-status"
import { RESULT_LEAD, RESULT_TITLE, WATCH_TIP } from "@/features/guided-capture/lib/run-copy"
import type { GuidedState, Stage } from "@/features/guided-capture/types"

const HEADLINE = "text-2xl leading-tight font-bold md:text-[1.75rem]"

type RunPanelProps = {
  state: GuidedState
  stage: Stage
  elapsed: number
  hint: string | null
  onStartAnyway: () => void
  onFocusLeave: () => void
  calibrate: boolean
  wide: boolean
  cuesUnderCamera: boolean
}

export function RunPanel({
  state,
  stage,
  elapsed,
  hint,
  onStartAnyway,
  onFocusLeave,
  calibrate,
  wide,
  cuesUnderCamera,
}: RunPanelProps) {
  const readout = calibrate ? (
    <CalibrationReadout check={state.check} now={state.now} checkEnd={state.checkEnd} result={state.result} />
  ) : null
  const trace = wide ? null : <PulseTrace samples={state.monitor.samples} />
  const liveAlerts = <RunAlerts errors={[state.monitor.error, state.monitor.notice]} />
  if (state.status === "checking" && state.check !== null) {
    return (
      <PanelLayout
        label="Setup check details"
        wide={wide}
        head={
          <>
            <h2 className={HEADLINE}>{state.check.shown === "allGood" ? "Looking good" : "Quick setup check"}</h2>
            <SetupCheckPrompt check={state.check} now={state.now} cuesUnderCamera={cuesUnderCamera} />
          </>
        }
        alerts={liveAlerts}
        main={
          <SetupCheckStatus
            check={state.check}
            now={state.now}
            onStartAnyway={onStartAnyway}
            onFocusLeave={onFocusLeave}
          />
        }
        side={
          <>
            <LiveReadings monitor={state.monitor} lastGoodBpm={state.lastGoodBpm} stage="warm-up" />
            {trace}
          </>
        }
        readout={readout}
      />
    )
  }
  if (stage === "warm-up" || stage === "counted") {
    const warmUp = stage === "warm-up"
    return (
      <PanelLayout
        label={warmUp ? "Warm-up details" : "Counting details"}
        wide={wide}
        head={
          <>
            <h2 className={HEADLINE}>{warmUp ? "Stay in frame. No need to watch." : "Counting. Hold still."}</h2>
            <p>
              {warmUp
                ? "Look out the window, think about lunch. Counting starts on its own, and we'll tell you."
                : "Breathe like normal. We'll tell you when it's done."}
            </p>
            <RunProgress stage={stage} elapsed={elapsed} />
            {hint === null ? null : (
              <p className="rounded-md border border-l-4 border-(--ds-edge) border-l-(--ds-count) bg-(--ds-surface) px-3 py-2.5">
                {hint}
              </p>
            )}
          </>
        }
        alerts={liveAlerts}
        side={
          <>
            <LiveReadings monitor={state.monitor} lastGoodBpm={state.lastGoodBpm} stage={stage} />
            {trace}
          </>
        }
        readout={readout}
      />
    )
  }
  if (stage === "result" && state.result !== null) {
    const { result } = state
    if (result.kind === "reading") {
      return (
        <PanelLayout
          label="Run details"
          wide={wide}
          head={<h2 className={HEADLINE}>{RESULT_TITLE[result.basis]}</h2>}
          main={
            <>
              <p>{RESULT_LEAD[result.basis]}</p>
              <p>{WATCH_TIP}</p>
            </>
          }
          readout={readout}
        />
      )
    }
    return (
      <PanelLayout
        label="Run details"
        wide={wide}
        head={
          <>
            <h2 className={HEADLINE}>Done, but no reading this time.</h2>
            <p>{`${result.why.message} ${result.why.action}`}</p>
          </>
        }
        main={<p className="font-mono text-sm text-(--ds-muted)">{`Ref: ${result.why.code}`}</p>}
        readout={readout}
      />
    )
  }
  if (state.endError !== null) {
    return (
      <PanelLayout
        label="Run details"
        wide={wide}
        main={<RunAlerts errors={[state.endError]} />}
        readout={null}
      />
    )
  }
  return (
    <PanelLayout
      label="Run plan"
      wide={wide}
      head={<h2 className={HEADLINE}>Two and a half minutes, mostly doing nothing.</h2>}
      main={
        <>
          <RunPlanList />
          <p>Leave your watch alone during the run. Check its history afterwards.</p>
        </>
      }
      readout={null}
    />
  )
}
