"use strict";

(() => {
  const $ = (id) => document.getElementById(id);

  const el = {
    uploader: $("uploader"),
    dropzone: $("dropzone"),
    fileInput: $("fileInput"),
    fileCard: $("fileCard"),
    fileName: $("fileName"),
    fileSize: $("fileSize"),
    removeFile: $("removeFile"),
    submitBtn: $("submitBtn"),
    submitLabel: $("submitLabel"),
    language: $("language"),
    limitChip: $("limitChip"),
    dropMeta: $("dropMeta"),
    serverWarning: $("serverWarning"),
    progressPanel: $("progressPanel"),
    progressTitle: $("progressTitle"),
    progressDetail: $("progressDetail"),
    progressTrack: $("progressTrack"),
    progressFill: $("progressFill"),
    progressPercent: $("progressPercent"),
    elapsedTime: $("elapsedTime"),
    progressHint: $("progressHint"),
    errorPanel: $("errorPanel"),
    errorTitle: $("errorTitle"),
    errorMessage: $("errorMessage"),
    errorHint: $("errorHint"),
    retryBtn: $("retryBtn"),
    resultPanel: $("resultPanel"),
    resultText: $("resultText"),
    resultMeta: $("resultMeta"),
    languageBadge: $("languageBadge"),
    copyBtn: $("copyBtn"),
    copyLabel: $("copyLabel"),
    downloadBtn: $("downloadBtn"),
    newBtn: $("newBtn"),
    copyFeedback: $("copyFeedback"),
    audioLimitText: $("audioLimitText"),
  };

  const state = {
    file: null,
    maxUploadMb: 100,
    maxAudioMinutes: 30,
    xhr: null,
    timerId: null,
    startedAt: 0,
    result: null,
    processing: false,
    copyTimer: null,
  };

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return "—";
    if (bytes < 1024) return `${bytes} B`;
    const units = ["KB", "MB", "GB"];
    let value = bytes / 1024;
    let index = 0;
    while (value >= 1024 && index < units.length - 1) {
      value /= 1024;
      index += 1;
    }
    const decimals = value >= 10 ? 1 : 2;
    return `${value.toFixed(decimals).replace(/\.0+$/, "")} ${units[index]}`;
  }

  function formatMinutes(minutes) {
    if (!Number.isFinite(minutes)) return "30 minutos";
    if (minutes < 1) return `${Math.round(minutes * 60)} segundos`;
    const rounded = Number.isInteger(minutes) ? String(minutes) : minutes.toFixed(1);
    return `${rounded} minutos`;
  }

  function formatDuration(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) return "—";
    if (seconds < 60) return `${Math.round(seconds)} s`;
    const total = Math.round(seconds);
    const hours = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours > 0) {
      return `${hours} h ${String(mins).padStart(2, "0")} min`;
    }
    return `${mins} min ${String(secs).padStart(2, "0")} s`;
  }

  function formatClock(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    const hours = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours > 0) {
      return `${hours}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
    }
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }

  function reducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function scrollToElement(element) {
    if (!element) return;
    element.scrollIntoView({
      behavior: reducedMotion() ? "auto" : "smooth",
      block: "start",
    });
  }

  async function loadConfig() {
    try {
      const response = await fetch("/api/config", {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const config = await response.json();

      state.maxUploadMb = Number(config.max_upload_mb) || 100;
      state.maxAudioMinutes = Number(config.max_audio_minutes) || 30;

      el.limitChip.textContent = `Máx. ${state.maxUploadMb} MB`;
      el.dropMeta.textContent =
        "OGG/Opus · M4A · MP3 · WAV · AMR · cualquier formato · " +
        `máx. ${state.maxUploadMb} MB`;
      el.audioLimitText.textContent = formatMinutes(state.maxAudioMinutes);
      el.serverWarning.hidden = config.ffmpeg_ready !== false;

      if (Array.isArray(config.languages) && config.languages.length > 0) {
        const previous = el.language.value;
        el.language.replaceChildren();
        for (const language of config.languages) {
          if (!language || !language.code) continue;
          const option = document.createElement("option");
          option.value = language.code;
          option.textContent = language.label || language.code;
          el.language.append(option);
        }
        const preferred = config.default_language || previous || "es";
        el.language.value = Array.from(el.language.options).some(
          (option) => option.value === preferred
        )
          ? preferred
          : "es";
      }
    } catch (error) {
      console.warn("No se pudo cargar la configuración del servidor.", error);
    }
  }

  function clearTimer() {
    if (state.timerId !== null) {
      window.clearInterval(state.timerId);
      state.timerId = null;
    }
  }

  function startTimer() {
    clearTimer();
    state.startedAt = Date.now();
    el.elapsedTime.textContent = "00:00";
    state.timerId = window.setInterval(() => {
      el.elapsedTime.textContent = formatClock((Date.now() - state.startedAt) / 1000);
    }, 500);
  }

  function setControlsDisabled(disabled) {
    el.submitBtn.disabled = disabled;
    el.language.disabled = disabled;
    el.removeFile.disabled = disabled;
    el.dropzone.classList.toggle("is-disabled", disabled);
  }

  function updateSubmitState() {
    const file = state.file;
    const tooLarge = Boolean(file && file.size > state.maxUploadMb * 1024 * 1024);
    const empty = Boolean(file && file.size === 0);
    el.submitBtn.disabled = !file || empty || tooLarge || state.processing;
  }

  function hideError() {
    el.errorPanel.hidden = true;
    el.errorHint.hidden = true;
    el.errorHint.textContent = "";
  }

  function hideResult() {
    el.resultPanel.hidden = true;
    el.resultText.textContent = "";
    el.resultMeta.textContent = "";
    el.copyFeedback.textContent = "";
    state.result = null;
  }

  function hideProgress() {
    el.progressPanel.hidden = true;
    el.progressTrack.classList.remove("is-indeterminate");
    el.progressFill.style.width = "0%";
    el.progressTrack.setAttribute("aria-valuenow", "0");
    el.progressPercent.textContent = "0%";
  }

  function showError(title, message, hint) {
    el.progressPanel.hidden = true;
    el.resultPanel.hidden = true;
    el.errorTitle.textContent = title;
    el.errorMessage.textContent = message;
    if (hint) {
      el.errorHint.textContent = hint;
      el.errorHint.hidden = false;
    } else {
      el.errorHint.textContent = "";
      el.errorHint.hidden = true;
    }
    el.errorPanel.hidden = false;
    scrollToElement(el.errorPanel);
  }

  function showResult(data) {
    hideError();
    hideProgress();
    state.result = data;

    el.resultText.textContent = data.text || "";
    el.languageBadge.textContent = data.language_label || data.language || "Idioma";
    el.resultMeta.textContent = [
      `${formatDuration(Number(data.duration_seconds))} de audio`,
      `${countWords(data.text)} palabras`,
      `modelo ${data.model || "Whisper"}`,
      `procesado en ${formatDuration(Number(data.processing_seconds))}`,
    ].join(" · ");

    el.copyLabel.textContent = "Copiar texto";
    el.copyFeedback.textContent = "";
    el.resultPanel.hidden = false;
    scrollToElement(el.resultPanel);
  }

  function countWords(text) {
    const clean = String(text || "").trim();
    return clean ? clean.split(/\s+/).length : 0;
  }

  function showFile(file) {
    if (state.processing) return;

    hideError();
    hideResult();
    state.file = file || null;

    if (!file) {
      el.fileCard.hidden = true;
      el.dropzone.hidden = false;
      updateSubmitState();
      return;
    }

    const tooLarge = file.size > state.maxUploadMb * 1024 * 1024;
    el.fileName.textContent = file.name || "Audio sin nombre";
    el.fileSize.textContent = tooLarge
      ? `${formatBytes(file.size)} · supera el límite de ${state.maxUploadMb} MB`
      : `${formatBytes(file.size)} · listo para transcribir`;
    el.fileCard.hidden = false;
    el.dropzone.hidden = true;

    if (file.size === 0) {
      showError(
        "El archivo está vacío",
        "No hay datos de audio en este archivo. Selecciona otra grabación.",
        "Comprueba que la exportación desde WhatsApp o tu app de mensajería haya terminado correctamente."
      );
    } else if (tooLarge) {
      showError(
        "El archivo es demasiado grande",
        `El límite es de ${state.maxUploadMb} MB y este archivo ocupa ${formatBytes(file.size)}.`,
        "Comprime el audio o divídelo en fragmentos más cortos antes de subirlo."
      );
    }

    updateSubmitState();
    el.submitBtn.focus({ preventScroll: true });
  }

  function clearFile() {
    if (state.processing) return;
    state.file = null;
    el.fileInput.value = "";
    el.fileCard.hidden = true;
    el.dropzone.hidden = false;
    hideError();
    hideResult();
    updateSubmitState();
    el.dropzone.focus({ preventScroll: true });
  }

  function resetAll() {
    if (state.processing) return;
    state.file = null;
    el.fileInput.value = "";
    el.fileCard.hidden = true;
    el.dropzone.hidden = false;
    hideError();
    hideResult();
    hideProgress();
    el.copyFeedback.textContent = "";
    updateSubmitState();
    scrollToElement(el.uploader);
    window.setTimeout(() => el.dropzone.focus({ preventScroll: true }), 250);
  }

  function beginProcessing() {
    state.processing = true;
    hideError();
    hideResult();
    el.progressPanel.hidden = false;
    el.progressTrack.classList.remove("is-indeterminate");
    el.progressFill.style.width = "0%";
    el.progressTrack.setAttribute("aria-valuenow", "0");
    el.progressPercent.textContent = "0%";
    el.progressTitle.textContent = "Preparando el envío…";
    el.progressDetail.textContent = "Subiendo el archivo al servidor.";
    el.progressHint.textContent =
      "La primera transcripción puede tardar más porque descarga el modelo de Whisper.";
    el.uploader.setAttribute("aria-busy", "true");
    setControlsDisabled(true);
    updateSubmitState();
    startTimer();
    scrollToElement(el.progressPanel);
  }

  function finishProcessing() {
    state.processing = false;
    state.xhr = null;
    clearTimer();
    hideProgress();
    el.uploader.setAttribute("aria-busy", "false");
    setControlsDisabled(false);
    updateSubmitState();
  }

  function setIndeterminate() {
    el.progressTrack.classList.add("is-indeterminate");
    el.progressTrack.removeAttribute("aria-valuenow");
    el.progressFill.style.width = "34%";
    el.progressPercent.textContent = "Procesando";
  }

  function updateUploadProgress(event) {
    if (!event.lengthComputable || !event.total) return;
    const percent = Math.min(92, Math.round((event.loaded / event.total) * 100));
    el.progressFill.style.width = `${percent}%`;
    el.progressTrack.setAttribute("aria-valuenow", String(percent));
    el.progressPercent.textContent = `${percent}%`;
    el.progressDetail.textContent =
      `Subiendo ${formatBytes(event.loaded)} de ${formatBytes(event.total)}.`;
  }

  function setTranscribingStage() {
    setIndeterminate();
    el.progressTitle.textContent = "Transcribiendo el audio…";
    el.progressDetail.textContent =
      "Whisper está procesando la voz y el vocabulario clínico. Esto puede tardar unos minutos.";
  }

  function parseErrorResponse(xhr) {
    try {
      const data = JSON.parse(xhr.responseText || "{}");
      return {
        detail: typeof data.detail === "string" ? data.detail : "",
        hint: typeof data.hint === "string" ? data.hint : "",
        code: typeof data.code === "string" ? data.code : "",
      };
    } catch {
      return { detail: "", hint: "", code: "" };
    }
  }

  function errorCopy(code, status) {
    const map = {
      archivo_vacio: [
        "El archivo está vacío",
        "Selecciona una grabación que contenga audio.",
      ],
      archivo_demasiado_grande: [
        "El archivo es demasiado grande",
        `El límite del servidor es de ${state.maxUploadMb} MB.`,
      ],
      audio_invalido: [
        "No pudimos leer el audio",
        "El archivo puede estar dañado o no ser un audio real.",
      ],
      conversion_fallida: [
        "No se pudo convertir el audio",
        "FFmpeg no pudo decodificar este archivo.",
      ],
      sin_voz: [
        "No se detectó voz",
        "El audio parece estar en silencio o solo contiene ruido.",
      ],
      audio_demasiado_largo: [
        "El audio es demasiado largo",
        `El límite es de ${formatMinutes(state.maxAudioMinutes)}.`,
      ],
      ffmpeg_no_disponible: [
        "Falta FFmpeg en el servidor",
        "Instala FFmpeg y reinicia la aplicación para poder convertir formatos.",
      ],
      modelo_no_disponible: [
        "No se pudo cargar Whisper",
        "Revisa la conexión y el espacio en disco del servidor.",
      ],
      tiempo_agotado: [
        "El procesamiento tardó demasiado",
        "Prueba con un audio más corto.",
      ],
      idioma_invalido: [
        "Idioma no válido",
        "Recarga la página y selecciona un idioma de la lista.",
      ],
      solicitud_invalida: [
        "Solicitud incompleta",
        "Adjunta un archivo de audio y vuelve a intentarlo.",
      ],
      error_interno: [
        "Error inesperado del servidor",
        "Revisa la consola del servidor o inténtalo de nuevo.",
      ],
    };
    if (map[code]) return map[code];
    if (status === 413) {
      return [
        "El archivo es demasiado grande",
        `El límite del servidor es de ${state.maxUploadMb} MB.`,
      ];
    }
    return [
      "No se pudo completar la transcripción",
      "Ocurrió un problema al procesar el audio. Inténtalo de nuevo.",
    ];
  }

  function handleFailure(xhr, fallbackMessage) {
    const parsed = parseErrorResponse(xhr);
    const [title, genericMessage] = errorCopy(parsed.code, xhr.status);
    const message = parsed.detail || fallbackMessage || genericMessage;
    showError(title, message, parsed.hint);
  }

  function sendTranscription() {
    if (!state.file || state.processing) return;

    if (state.file.size === 0) {
      showError(
        "El archivo está vacío",
        "Selecciona una grabación que contenga audio.",
        "Vuelve a exportar el audio desde la aplicación de mensajería."
      );
      return;
    }
    if (state.file.size > state.maxUploadMb * 1024 * 1024) {
      showError(
        "El archivo es demasiado grande",
        `El límite es de ${state.maxUploadMb} MB.`,
        "Comprime el audio o divídelo en fragmentos más cortos."
      );
      return;
    }

    beginProcessing();
    const formData = new FormData();
    formData.append("file", state.file, state.file.name || "audio");
    formData.append("language", el.language.value || "es");

    const xhr = new XMLHttpRequest();
    state.xhr = xhr;
    xhr.open("POST", "/api/transcribe", true);
    xhr.setRequestHeader("Accept", "application/json");
    xhr.timeout = 0;

    xhr.upload.addEventListener("progress", updateUploadProgress);
    xhr.upload.addEventListener("load", setTranscribingStage);

    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        let data = null;
        try {
          data = JSON.parse(xhr.responseText || "{}");
        } catch {
          data = null;
        }
        if (!data || typeof data.text !== "string") {
          showError(
            "Respuesta inesperada del servidor",
            "La transcripción llegó en un formato que la interfaz no puede leer.",
            "Revisa la consola del servidor y vuelve a intentarlo."
          );
        } else {
          showResult(data);
        }
      } else {
        handleFailure(xhr);
      }
      finishProcessing();
    });

    xhr.addEventListener("error", () => {
      showError(
        "No se pudo conectar con el servidor",
        "Comprueba que la aplicación siga en ejecución y que la red esté disponible.",
        "Si el servidor se reinició, vuelve a cargar la página."
      );
      finishProcessing();
    });

    xhr.addEventListener("abort", () => {
      showError(
        "Envío cancelado",
        "La transcripción se interrumpió antes de terminar.",
        "Puedes intentarlo de nuevo con el mismo archivo."
      );
      finishProcessing();
    });

    try {
      xhr.send(formData);
    } catch {
      showError(
        "No se pudo enviar el archivo",
        "El navegador no pudo iniciar la solicitud.",
        "Recarga la página y vuelve a intentarlo."
      );
      finishProcessing();
    }
  }

  async function copyToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "");
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    document.body.append(helper);
    helper.select();
    const copied = document.execCommand("copy");
    helper.remove();
    if (!copied) throw new Error("execCommand copy failed");
  }

  async function handleCopy() {
    if (!state.result || !state.result.text) return;
    try {
      await copyToClipboard(state.result.text);
      el.copyLabel.textContent = "Copiado";
      el.copyFeedback.textContent = "Texto copiado al portapapeles.";
    } catch {
      el.copyFeedback.textContent =
        "No se pudo copiar automáticamente. Selecciona el texto y cópialo con Ctrl+C.";
    }
    if (state.copyTimer) window.clearTimeout(state.copyTimer);
    state.copyTimer = window.setTimeout(() => {
      el.copyLabel.textContent = "Copiar texto";
      el.copyFeedback.textContent = "";
    }, 2400);
  }

  function timestampForFile() {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, "0");
    return (
      `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-` +
      `${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`
    );
  }

  function handleDownload() {
    if (!state.result || !state.result.text) return;
    const blob = new Blob([state.result.text], {
      type: "text/plain;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `transcripcion-${timestampForFile()}.txt`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1500);
    el.copyFeedback.textContent = "Archivo .txt descargado.";
  }

  el.dropzone.addEventListener("click", () => {
    if (state.processing) return;
    el.fileInput.value = "";
    el.fileInput.click();
  });

  el.dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (state.processing) return;
      el.fileInput.value = "";
      el.fileInput.click();
    }
  });

  ["dragenter", "dragover"].forEach((eventName) => {
    el.dropzone.addEventListener(eventName, (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (!state.processing) el.dropzone.classList.add("is-dragging");
    });
  });

  el.dropzone.addEventListener("dragleave", (event) => {
    event.preventDefault();
    if (!el.dropzone.contains(event.relatedTarget)) {
      el.dropzone.classList.remove("is-dragging");
    }
  });

  el.dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    event.stopPropagation();
    el.dropzone.classList.remove("is-dragging");
    if (state.processing) return;
    const files = event.dataTransfer ? event.dataTransfer.files : null;
    if (files && files.length > 0) {
      showFile(files[0]);
    }
  });

  el.fileInput.addEventListener("change", () => {
    if (el.fileInput.files && el.fileInput.files.length > 0) {
      showFile(el.fileInput.files[0]);
    }
  });

  el.removeFile.addEventListener("click", clearFile);
  el.submitBtn.addEventListener("click", sendTranscription);
  el.retryBtn.addEventListener("click", () => {
    hideError();
    if (state.file) {
      el.submitBtn.focus({ preventScroll: true });
      scrollToElement(el.uploader);
    } else {
      el.dropzone.focus({ preventScroll: true });
    }
  });
  el.copyBtn.addEventListener("click", handleCopy);
  el.downloadBtn.addEventListener("click", handleDownload);
  el.newBtn.addEventListener("click", resetAll);

  updateSubmitState();
  loadConfig();
})();
