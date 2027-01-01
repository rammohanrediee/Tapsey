"use client";

import { useCallback, useId, useRef, useState } from "react";
import { ChatComposer, ChatSendButton } from "@astryxdesign/core/Chat";
import { Button } from "@astryxdesign/core/Button";
import { Icon } from "@astryxdesign/core/Icon";
import { PaperClipIcon, XMarkIcon } from "@heroicons/react/24/outline";
import styles from "./chat-workspace.module.css";

const RESUME_ACCEPT = ".pdf,.docx";
const RESUME_MAX_BYTES = 5 * 1024 * 1024;

type TalChatComposerProps = {
  id?: string;
  onSend: (text: string, file: File | null) => Promise<void>;
  disabled?: boolean;
  connecting?: boolean;
  attachedName?: string;
};

export function TalChatComposer({
  id,
  onSend,
  disabled = false,
  connecting = false,
  attachedName,
}: TalChatComposerProps) {
  const [error, setError] = useState("");
  const [value, setValue] = useState("");
  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const fileInputId = useId();
  const hintId = useId();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const clearResume = useCallback(() => {
    setResumeFile(null);
    setError("");
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }, []);

  const onPickResume = useCallback((file: File | null) => {
    if (!file) {
      setResumeFile(null);
      return;
    }
    if (file.size > RESUME_MAX_BYTES) {
      setError("Résumé must be 5 MB or smaller.");
      setResumeFile(null);
      return;
    }
    setError("");
    setResumeFile(file);
  }, []);

  const performSend = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed && !resumeFile) return;
      try {
        await onSend(trimmed, resumeFile);
        setError("");
        setValue("");
        setResumeFile(null);
        if (fileInputRef.current) {
          fileInputRef.current.value = "";
        }
      } catch (caught) {
        const message =
          caught instanceof Error ? caught.message : "Could not send your message.";
        setError(message);
        setValue(text);
      }
    },
    [onSend, resumeFile],
  );

  const canSend = Boolean(value.trim() || resumeFile) && !disabled;
  const resumeLabel = resumeFile?.name ?? attachedName;

  const resumeChip = resumeLabel ? (
    <span className={styles.resumeChip}>
      <span className={styles.resumeChipLabel} title={resumeLabel}>
        {resumeLabel}
      </span>
      <button
        type="button"
        className={styles.resumeChipRemove}
        aria-label="Remove résumé"
        disabled={disabled}
        onClick={clearResume}
      >
        <Icon icon={XMarkIcon} size="sm" />
      </button>
    </span>
  ) : null;

  return (
    <div className={styles.composerDock}>
      {error ? (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      ) : null}
      <div className={styles.composerForm}>
        <input
          ref={fileInputRef}
          id={fileInputId}
          type="file"
          accept={RESUME_ACCEPT}
          hidden
          disabled={disabled}
          onChange={(event) => {
            const file = event.target.files?.[0] ?? null;
            onPickResume(file);
          }}
        />
        <p id={hintId} className={styles.srOnly}>
          Enter to send. Shift+Enter for a new line. Attach a PDF or DOCX résumé up to 5 MB.
        </p>
        {resumeChip ? <div className={styles.resumeChipRow}>{resumeChip}</div> : null}
        <ChatComposer
          id={id}
          className={styles.astryxComposer}
          elevation="none"
          density="compact"
          isDisabled={disabled}
          value={value}
          onChange={setValue}
          onSubmit={performSend}
          placeholder="Ask Tapsey…"
          aria-describedby={hintId}
          footerActions={
            <Button
              label="Attach PDF or DOCX résumé"
              variant="ghost"
              size="md"
              icon={<Icon icon={PaperClipIcon} size="sm" />}
              isIconOnly
              isDisabled={disabled}
              onClick={() => fileInputRef.current?.click()}
            />
          }
          sendButton={
            connecting && disabled ? (
              <ChatSendButton isDisabled onSend={() => undefined} />
            ) : (
              <ChatSendButton isDisabled={!canSend} onSend={() => performSend(value)} />
            )
          }
        />
      </div>
    </div>
  );
}