import { ShieldAlert } from 'lucide-react'
import { GlassButton } from '@/components/liquid-glass'
import {
  GlassDialog,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'
import { useAppStore } from '@/stores/appStore'

export function AdminDialog() {
  const { adminPromptOpen, setAdminPromptOpen, adminPromptReason, handleRelaunchAsAdmin, t } = useAppStore()

  return (
    <GlassDialog open={adminPromptOpen} onOpenChange={setAdminPromptOpen}>
      <GlassDialogContent className="max-w-md p-6">
        <div className="flex items-center gap-2.5">
          <ShieldAlert className="size-5 shrink-0 text-amber-400" />
          <GlassDialogTitle className="text-base font-semibold text-white">
            {t('admin_dialog.title', 'Administrator Privileges Required')}
          </GlassDialogTitle>
        </div>

        <GlassDialogDescription className="mt-2 text-xs leading-relaxed text-zinc-300">
          {adminPromptReason ||
            t(
              'admin_dialog.message',
              'VPN (TUN) mode, SNI spoofing, and core updates require running XenRay as Administrator.',
            )}
        </GlassDialogDescription>

        <div className="mt-5 flex items-center justify-end gap-2">
          <GlassButton size="sm" onClick={() => setAdminPromptOpen(false)}>
            {t('close_dialog.cancel', 'Cancel')}
          </GlassButton>
          <GlassButton
            size="sm"
            material="tinted"
            className="bg-purple-600 text-white"
            onClick={() => void handleRelaunchAsAdmin()}
          >
            {t('admin_dialog.relaunch', 'Restart as Administrator')}
          </GlassButton>
        </div>
      </GlassDialogContent>
    </GlassDialog>
  )
}
