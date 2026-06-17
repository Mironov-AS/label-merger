import { useRef, useState } from "react";
import "./App.css";

const API_URL = import.meta.env.VITE_API_URL || "/api";

function App() {
  const [assemblyFile, setAssemblyFile] = useState(null);
  const [ticketsFile, setTicketsFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [resultUrl, setResultUrl] = useState(null);
  const [info, setInfo] = useState(null);
  const objectRef = useRef(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setResultUrl(null);
    setInfo(null);

    if (!assemblyFile || !ticketsFile) {
      setError("Загрузите оба PDF-файла");
      return;
    }

    const formData = new FormData();
    formData.append("assembly_pdf", assemblyFile);
    formData.append("tickets_pdf", ticketsFile);

    setLoading(true);
    try {
      const res = await fetch(`${API_URL}/process`, {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        let detail = `Ошибка ${res.status}`;
        try {
          const data = await res.json();
          if (data.detail) detail = data.detail;
        } catch {
          const text = await res.text();
          if (text) detail = text.slice(0, 200);
        }
        throw new Error(detail);
      }

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      setResultUrl(url);
      setInfo({
        filename:
          ticketsFile.name.replace(/\.pdf$/i, "") + "_merged.pdf" || "merged.pdf",
        size: blob.size,
      });
    } catch (err) {
      setError(err.message || "Неизвестная ошибка");
    } finally {
      setLoading(false);
    }
  };

  const formatSize = (bytes) => {
    if (bytes < 1024) return bytes + " Б";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " КБ";
    return (bytes / (1024 * 1024)).toFixed(1) + " МБ";
  };

  return (
    <div className="app">
      <header className="header">
        <h1>Сборка этикеток</h1>
        <p>
          Загрузите лист подбора и PDF с этикетками. Сервис добавит на каждую
          этикетку артикул и название товара по номеру заказа.
        </p>
      </header>

      <form className="upload-form" onSubmit={handleSubmit}>
        <div className="file-inputs">
          <label className="file-label">
            <span className="file-title">Лист подбора</span>
            <span className="file-hint">PDF со списком заказов</span>
            <input
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => setAssemblyFile(e.target.files?.[0] || null)}
            />
            {assemblyFile && (
              <span className="file-name">{assemblyFile.name}</span>
            )}
          </label>

          <label className="file-label">
            <span className="file-title">Этикетки</span>
            <span className="file-hint">PDF со страницами этикеток</span>
            <input
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => setTicketsFile(e.target.files?.[0] || null)}
            />
            {ticketsFile && (
              <span className="file-name">{ticketsFile.name}</span>
            )}
          </label>
        </div>

        <button
          type="submit"
          className="submit-btn"
          disabled={loading || !assemblyFile || !ticketsFile}
        >
          {loading ? "Обработка…" : "Объединить и скачать"}
        </button>
      </form>

      {error && <div className="error">{error}</div>}

      {resultUrl && (
        <section className="result">
          <div className="result-header">
            <div>
              <h2>Готовый PDF</h2>
              {info && (
                <p className="result-meta">
                  {info.filename} · {formatSize(info.size)}
                </p>
              )}
            </div>
            <a
              href={resultUrl}
              download={info?.filename || "merged.pdf"}
              className="download-btn"
            >
              Скачать PDF
            </a>
          </div>

          <div className="preview-wrap">
            <object
              ref={objectRef}
              data={resultUrl}
              type="application/pdf"
              className="pdf-preview"
            >
              <p>Браузер не поддерживает предпросмотр PDF.</p>
            </object>
          </div>
        </section>
      )}
    </div>
  );
}

export default App;
