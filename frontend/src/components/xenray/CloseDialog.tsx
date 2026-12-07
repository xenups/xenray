import { useState } from 'react'
import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'
import { GlassButton } from '@/components/liquid-glass'
import {
  GlassDialog,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'
import { useAppStore } from '@/stores/appStore'

export function CloseDialog() {
  const { closeDialogOpen, setCloseDialogOpen, handleMinimizeToTray, handleQuitApp, t } = useAppStore()
  const [remember, setRemember] = useState(false)

  return (
    <GlassDialog open={closeDialogOpen} onOpenChange={setCloseDialogOpen}>
      <GlassDialogContent className="max-w-md p-6">
        <GlassDialogTitle className="text-lg font-semibold text-white">
          {t('close_dialog.title', 'Close XenRay?')}
        </GlassDialogTitle>
        <GlassDialogDescription className="mt-1.5 text-sm text-zinc-400">
          {t('close_dialog.message', 'Minimize XenRay to the system tray to keep your VPN connection active, or quit completely.')}
        </GlassDialogDescription>

        <div className="mt-4">
          <Checkbox
            checked={remember}
            onChange={setRemember}
            theme="dark"
            color="#8b5cf6"
            size="sm"
            label={t('close_dialog.remember', 'Remember my choice')}
          />
        </div>

        <div className="mt-6 flex items-center justify-end gap-2">
          <GlassButton size="md" onClick={() => setCloseDialogOpen(false)}>
            {t('close_dialog.cancel', 'Cancel')}
          </GlassButton>
          <GlassButton
            size="md"
            material="tinted"
            className="bg-violet-600 text-white"
            onClick={() => void handleMinimizeToTray(remember)}
          >
            {t('close_dialog.minimize', 'Minimize to Tray')}
          </GlassButton>
          <GlassButton
            size="md"
            material="tinted"
            className="bg-rose-600 text-white"
            onClick={() => void handleQuitApp()}
          >
            {t('close_dialog.exit', 'Quit')}
          </GlassButton>
        </div>
      </GlassDialogContent>
    </GlassDialog>
  )
}
