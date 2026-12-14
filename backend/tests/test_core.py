from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.database.db import Database
from app.database.repository import Repository
from app.converters.book_compiler import BookCompiler
from app.converters.converter_engine import ConverterEngine
from app.filesystem.transaction_manager import TransactionManager
from app.intelligence.clusterer import Clusterer
from app.intelligence.embedder import Embedder
from app.intelligence.sequencer_dag import PrerequisiteSequencer
from app.models.api_schema import PlanOperation
from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode, SequenceSignal
from app.parsers.docx_parser import DOCXParser
from app.parsers.pdf_parser import PDFParser
from app.parsers.pptx_parser import PPTXParser
from app.parsers.text_parser import TextParser


class ScanConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_scan_parses_multiple_files_concurrently_and_preserves_order(self) -> None:
        from app.main import _parse_documents

        paths = [Path(f"document-{index}.txt") for index in range(4)]
        barrier = threading.Barrier(len(paths))

        def parse_together(path: Path) -> tuple[DocumentAST, bool]:
            barrier.wait(timeout=5)
            return DocumentAST(
                file_path=str(path),
                sha256_hash=hashlib.sha256(str(path).encode()).hexdigest(),
                file_size=0,
                extension=".txt",
                title=path.stem,
            ), False

        with patch("app.main._parse_cached", side_effect=parse_together):
            parsed = await _parse_documents(paths, "scan_progress")

        self.assertEqual([item.document.file_path for item in parsed], [str(path) for path in paths])


class ParserTests(unittest.TestCase):
    def test_markdown_ast_retains_structures_and_roman_ordinal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "Ders II - Temel.md"
            path.write_text(
                "# Algoritma\n\nTanım: Bir problemin çözüm adımları.\n\n$$\nx^2 + y^2\n$$\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n```py\nx = 2\n```\n",
                encoding="utf-8",
            )
            ast = TextParser().parse(path)
            self.assertEqual(ast.title, "Algoritma")
            self.assertEqual(ast.sections[-1].tables[0][1], ["1", "2"])
            self.assertEqual(ast.sections[-1].code_blocks, ["x = 2"])
            self.assertEqual(ast.sections[-1].equations, ["x^2 + y^2"])
            signal = next(item for item in ast.explicit_sequence_signals if item.source == "filename")
            self.assertEqual(signal.number, 2)

    def test_docx_keeps_tables_between_paragraphs(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ordered.docx"
            document = Document()
            document.add_heading("Temel", level=1)
            document.add_paragraph("Before table")
            numbered = document.add_paragraph("Numbered without explicit indentation")
            p_properties = numbered._p.get_or_add_pPr()
            num_properties = p_properties.get_or_add_numPr()
            num_properties.get_or_add_ilvl().val = 0
            num_properties.get_or_add_numId().val = 1
            table = document.add_table(rows=1, cols=1)
            table.cell(0, 0).text = "Cell value"
            document.add_paragraph("After table")
            document.save(path)
            parsed = DOCXParser().parse(path)
            section = parsed.sections[-1]
            self.assertEqual(
                section.paragraphs,
                ["Before table", "• Numbered without explicit indentation", "After table"],
            )
            self.assertEqual(section.tables[0][0][0], "Cell value")

    def test_pptx_and_pdf_are_parsed_as_documents(self) -> None:
        import pymupdf
        from pptx import Presentation

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            slide_path = root / "slides.pptx"
            presentation = Presentation()
            slide = presentation.slides.add_slide(presentation.slide_layouts[1])
            slide.shapes.title.text = "Lecture 1"
            slide.placeholders[1].text = "Core concepts"
            presentation.save(slide_path)
            parsed_slide = PPTXParser().parse(slide_path)
            self.assertEqual(parsed_slide.page_count, 1)
            self.assertIn("Core concepts", parsed_slide.full_text)

            pdf_path = root / "notes.pdf"
            pdf = pymupdf.open()
            page = pdf.new_page()
            page.insert_text((72, 72), "PDF heading", fontsize=24)
            page.insert_text((72, 110), "Readable body", fontsize=11)
            pdf.set_metadata({"title": "PDF title"})
            pdf.save(pdf_path)
            pdf.close()
            parsed_pdf = PDFParser().parse(pdf_path)
            self.assertEqual(parsed_pdf.title, "PDF title")
            self.assertIn("Readable body", parsed_pdf.full_text)

    def test_pdf_skips_expensive_table_detection_without_page_drawings(self) -> None:
        import pymupdf

        with tempfile.TemporaryDirectory() as temporary:
            pdf_path = Path(temporary) / "plain-text.pdf"
            pdf = pymupdf.open()
            page = pdf.new_page()
            page.insert_text((72, 72), "Plain text without vector tables", fontsize=12)
            pdf.save(pdf_path)
            pdf.close()
            with patch.object(pymupdf.Page, "find_tables", side_effect=AssertionError("should be skipped")):
                parsed = PDFParser().parse(pdf_path)
            self.assertIn("Plain text without vector tables", parsed.full_text)

    def test_pdf_extracts_tables_from_pages_with_drawings(self) -> None:
        import pymupdf

        with tempfile.TemporaryDirectory() as temporary:
            pdf_path = Path(temporary) / "table.pdf"
            pdf = pymupdf.open()
            page = pdf.new_page()
            for x in (72, 180, 288):
                page.draw_line((x, 72), (x, 132))
            for y in (72, 102, 132):
                page.draw_line((72, y), (288, y))
            page.insert_text((80, 92), "Course")
            page.insert_text((188, 92), "Week")
            page.insert_text((80, 122), "Math")
            page.insert_text((188, 122), "1")
            pdf.save(pdf_path)
            pdf.close()
            parsed = PDFParser().parse(pdf_path)
            self.assertEqual(parsed.sections[0].tables[0][0][:2], ["Course", "Week"])


class SequencerTests(unittest.TestCase):
    @staticmethod
    def document(path: str, lesson: int, title: str) -> DocumentAST:
        return DocumentAST(
            file_path=path,
            sha256_hash=f"{lesson:064x}",
            file_size=10,
            extension=".txt",
            title=title,
            headings=[HeadingNode(level=1, text=title, page=1)],
            sections=[SectionNode(heading=title, paragraphs=[f"Lesson {lesson} material"])],
            explicit_sequence_signals=[
                SequenceSignal(kind="ders", value=f"Ders {lesson}", number=lesson, source="filename")
            ],
        )

    def test_explicit_ordinals_create_dag_in_sequence(self) -> None:
        course = [
            self.document("late.txt", 3, "Uygulama"),
            self.document("early.txt", 1, "Giriş"),
            self.document("middle.txt", 2, "Temel Kavramlar"),
        ]
        result = PrerequisiteSequencer().sequence(course)
        self.assertEqual([item.title for item in result.ordered], ["Giriş", "Temel Kavramlar", "Uygulama"])
        self.assertTrue(result.graph.has_edge(1, 2))
        self.assertTrue(result.graph.has_edge(2, 0))

    def test_cached_embeddings_do_not_transform_an_empty_fallback_batch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "state.sqlite3")
            database.initialize()
            repository = Repository(database)
            embedder = Embedder(repository)
            document = DocumentAST(
                file_path="cached.txt",
                sha256_hash=hashlib.sha256(b"cached document").hexdigest(),
                file_size=15,
                extension=".txt",
                title="Cached document",
                sections=[SectionNode(paragraphs=["Cached embedding test content"])],
            )
            first = embedder.embed_documents([document])
            with patch.object(
                embedder._fallback,
                "transform",
                side_effect=AssertionError("fallback should not run for a full cache hit"),
            ):
                second = embedder.embed_documents([document])
            self.assertEqual(first.shape, second.shape)
            self.assertEqual(first.tolist(), second.tolist())

    def test_single_document_forms_a_cluster(self) -> None:
        document = self.document("only.txt", 1, "Temel Kavramlar")
        embedding = Embedder().embed_documents([document])
        groups = Clusterer().cluster([document], embedding)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["document_paths"], ["only.txt"])

    def test_small_document_sets_stay_in_one_cluster(self) -> None:
        documents = [self.document(f"lesson-{index}.txt", index, f"Topic {index} fundamentals") for index in range(1, 4)]
        groups = Clusterer().cluster(documents, Embedder().embed_documents(documents))
        self.assertEqual(len(groups), 1)  # fewer than 4 documents: a split would not be meaningful

    def test_large_document_sets_use_pca_and_hdbscan(self) -> None:
        documents = [
            self.document(f"lesson-{index}.txt", index, f"Topic {index} fundamentals")
            for index in range(1, 401)
        ]
        vectors = Embedder().embed_documents(documents)
        with patch.object(Clusterer, "_pca_hdbscan", wraps=Clusterer._pca_hdbscan) as large_path:
            groups = Clusterer().cluster(documents, vectors)
        large_path.assert_called_once()
        self.assertEqual(sum(len(group["document_paths"]) for group in groups), 400)


class TransactionTests(unittest.TestCase):
    def test_database_enables_wal_once_and_persists_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "state.sqlite3")
            database.initialize()
            with database.connect() as connection:
                journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(journal_mode.casefold(), "wal")

    def test_move_is_hash_checked_and_reversible(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "lesson.txt"
            source.write_text("original content", encoding="utf-8")
            database = Database(root / "state.sqlite3")
            database.initialize()
            manager = TransactionManager(Repository(database))
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            plan = manager.create_dry_run_plan(
                root,
                [PlanOperation(
                    original_path=str(source),
                    new_path=str(root / "Course" / "01_lesson.txt"),
                    op_type="move",
                    file_hash=digest,
                    reason="test",
                )],
            )
            self.assertEqual(plan.operations[0].file_hash, digest)
            manager.execute_batch(plan.batch_id)
            target = root / "Course" / "01_lesson.txt"
            self.assertEqual(target.read_text(encoding="utf-8"), "original content")
            manager.rollback_batch(plan.batch_id)
            self.assertTrue(source.is_file())
            self.assertFalse(target.exists())
            self.assertFalse((root / "Course").exists())

    def test_execute_can_skip_selected_operations_and_rollback_rest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sources = [root / "first.txt", root / "second.txt"]
            operations = []
            for index, source in enumerate(sources, start=1):
                source.write_text(f"lesson {index}", encoding="utf-8")
                operations.append(PlanOperation(
                    original_path=str(source),
                    new_path=str(root / "Course" / f"{index:02d}_{source.name}"),
                    op_type="move",
                    file_hash=hashlib.sha256(source.read_bytes()).hexdigest(),
                    reason="test",
                ))
            database = Database(root / "state.sqlite3")
            database.initialize()
            manager = TransactionManager(Repository(database))
            plan = manager.create_dry_run_plan(root, operations)
            result = manager.execute_batch(plan.batch_id, [str(sources[1])])
            batch = Repository(database).get_batch(plan.batch_id)
            first_target = root / "Course" / "01_first.txt"
            second_target = root / "Course" / "02_second.txt"
            self.assertEqual(result["completed_operations"], 1)
            self.assertEqual(batch["summary_json"]["count"], 1)
            self.assertEqual(batch["summary_json"]["skipped_count"], 1)
            self.assertTrue(first_target.is_file())
            self.assertTrue(sources[1].is_file())
            manager.rollback_batch(plan.batch_id)
            self.assertTrue(sources[0].is_file())
            self.assertTrue(sources[1].is_file())
            self.assertFalse(first_target.exists())
            self.assertFalse(second_target.exists())

    def test_generated_conversion_can_be_undone_without_touching_source(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "notes.md"
            source.write_text("# Başlık\n\nYerel içerik.\n", encoding="utf-8")
            output = ConverterEngine().convert(source, "pdf")
            database = Database(root / "state.sqlite3")
            database.initialize()
            manager = TransactionManager(Repository(database))
            manager.record_generated_output(
                source, output, hashlib.sha256(source.read_bytes()).hexdigest()
            )
            batches = Repository(database).list_batches()
            self.assertEqual(batches[0]["operation_type"], "convert")
            manager.rollback_batch(batches[0]["batch_id"])
            self.assertTrue(source.is_file())
            self.assertFalse(output.exists())

    def test_ast_converter_handles_docx_pdf_and_html_targets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "lecture.md"
            source.write_text("# Lecture One\n\nA local conversion test.\n", encoding="utf-8")
            converter = ConverterEngine()
            docx_path = converter.convert(source, "docx")
            self.assertTrue(DOCXParser().parse(docx_path).headings)
            with patch("app.converters.converter_engine._word_docx_to_pdf", return_value=False):
                pdf_path = converter.convert(docx_path, "pdf")
            self.assertTrue(PDFParser().parse(pdf_path).full_text)
            converted_docx = converter.convert(pdf_path, "docx")
            self.assertTrue(DOCXParser().parse(converted_docx).full_text)
            html_path = converter.convert(source, "html")
            self.assertIn("<html", html_path.read_text(encoding="utf-8"))

    def test_book_compiler_produces_linked_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = root / "01.md"
            second = root / "02.md"
            first.write_text("# Giriş\n\nİlk ders.", encoding="utf-8")
            second.write_text("# Uygulama\n\nİkinci ders.", encoding="utf-8")
            output = BookCompiler().compile([first, second], root / "book.pdf")
            import pymupdf as fitz

            with fitz.open(output) as book:
                self.assertEqual(len(book.get_toc()), 2)
                self.assertIn("Çalışma Kitabı", book[0].get_text().replace("\u00a0", " "))

    def test_compile_sync_increments_existing_output_and_emits_progress(self) -> None:
        import app.main as app_module
        from app.main import CompileRequest, _compile_sync

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            # Hermetic DB: the module-global repository points at the real
            # %LOCALAPPDATA% database, which does not exist on a fresh machine
            # (e.g. CI runners) where no table has been initialized yet.
            database = Database(root / "state.sqlite3")
            database.initialize()
            repository = Repository(database)
            first = root / "01.md"
            first.write_text("# Giriş\n\nİlk ders.", encoding="utf-8")
            target = root / "Calisma_Kitabi.pdf"
            target.write_bytes(b"existing")
            events: list[dict[str, object]] = []
            with (
                patch.object(app_module, "repository", repository),
                patch.object(app_module, "database", database),
                patch.object(app_module, "transaction_manager", TransactionManager(repository)),
            ):
                result = _compile_sync(
                    CompileRequest(source_paths=[str(first)], output_path=str(target), title="Çalışma Kitabı"),
                    notify=events.append,
                )
            self.assertEqual(Path(result["output_path"]).name, "Calisma_Kitabi_2.pdf")
            self.assertTrue(Path(result["output_path"]).is_file())
            self.assertTrue(any(event.get("type") == "compile_progress" for event in events))

    def test_docx_and_pdf_images_are_preserved_across_convert_and_compile(self) -> None:
        import io
        import pymupdf as fitz
        from docx import Document
        from docx.shared import Inches

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 128, 96), False)  # >= figures_min_side
            pix.clear_with(200)
            png_bytes = pix.tobytes("png")

            docx_source = root / "illustrated.docx"
            doc = Document()
            doc.add_heading("Görselli Ders", level=1)
            doc.add_paragraph(" Grafik öncesi açıklama.")
            doc.add_picture(io.BytesIO(png_bytes), width=Inches(1.5))
            doc.add_paragraph("Grafik sonrası açıklama.")
            doc.save(docx_source)

            converter = ConverterEngine()
            with patch("app.converters.converter_engine._word_docx_to_pdf", return_value=False):
                pdf_out = converter.convert(docx_source, "pdf")
            with fitz.open(pdf_out) as pdf_doc:
                self.assertGreaterEqual(len(pdf_doc[0].get_images(full=True)), 1)

            html_out = converter.convert(docx_source, "html")
            self.assertIn("data:image/png;base64,", html_out.read_text(encoding="utf-8"))

            book_pdf = root / "study_book.pdf"
            with patch("app.converters.book_compiler._word_docx_to_pdf", return_value=False):
                BookCompiler().compile([docx_source, pdf_out], book_pdf)
            with fitz.open(book_pdf) as compiled_pdf:
                total_images = sum(len(page.get_images(full=True)) for page in compiled_pdf)
                self.assertGreaterEqual(total_images, 2)

            book_docx = root / "study_book.docx"
            BookCompiler().compile([docx_source, pdf_out], book_docx)
            compiled_docx = Document(book_docx)
            self.assertGreaterEqual(len(compiled_docx.inline_shapes), 2)


    def test_pick_folder_returns_resolved_path(self) -> None:
        from app.main import pick_folder

        with tempfile.TemporaryDirectory() as temporary:
            with patch("app.main._pick_folder_native", return_value=temporary):
                response = pick_folder()
                self.assertEqual(response.path, str(Path(temporary).resolve()))

    def test_pick_folder_returns_empty_on_cancel(self) -> None:
        from app.main import pick_folder

        with patch("app.main._pick_folder_native", return_value=""):
            response = pick_folder()
            self.assertEqual(response.path, "")


class FigureAndOcrTests(unittest.TestCase):
    def test_figure_collector_applies_min_side_background_repeat_and_cap_filters(self) -> None:
        from app.parsers.figure_utils import FigureCollector

        collector = FigureCollector(min_side=8, max_per_doc=2)
        # Too small to read.
        self.assertIsNone(collector.add(page=0, width_px=6, height_px=30, raw=b"tiny"))
        # A raster covering the page is a scan background, not a figure.
        self.assertIsNone(
            collector.add(page=0, width_px=40, height_px=30, raw=b"scan", page_width_px=40, page_height_px=31)
        )
        # The same digest on most pages is document chrome (a logo).
        for page in (1, 2, 3):
            self.assertIsNotNone(collector.add(page=page, width_px=10, height_px=12, raw=b"logo"))
        self.assertIsNotNone(collector.add(page=4, width_px=20, height_px=24, raw=b"chart-1"))
        self.assertIsNotNone(collector.add(page=4, width_px=20, height_px=24, raw=b"chart-2"))
        self.assertIsNotNone(collector.add(page=4, width_px=16, height_px=16, raw=b"chart-small"))

        nodes = FigureCollector.nodes(collector.finish(page_count=4))
        self.assertEqual(
            {node.id for node in nodes},
            {hashlib.sha256(b"chart-1").hexdigest(), hashlib.sha256(b"chart-2").hexdigest()},
        )
        self.assertTrue(all(node.page == 4 and node.section == 0 for node in nodes))

    def test_ocr_preprocess_stretches_contrast_and_blank_pages_are_skipped(self) -> None:
        from app.parsers.ocr_engine import is_blank_page, preprocess_image

        image = np.full((40, 40, 3), 10, dtype=np.uint8)
        image[10:20, 10:20] = 250  # enough bright pixels to anchor the 99th percentile
        processed = preprocess_image(image)
        self.assertEqual(processed.shape, (40, 40, 3))
        self.assertEqual(processed.dtype, np.uint8)
        self.assertEqual(int(processed.min()), 0)
        self.assertEqual(int(processed.max()), 255)

        self.assertTrue(is_blank_page(np.full((60, 60), 255, dtype=np.uint8)))
        self.assertTrue(is_blank_page(np.full((60, 60, 3), 255, dtype=np.uint8)))
        inked = np.full((60, 60), 255, dtype=np.uint8)
        inked[10:20, 10:30] = 0
        self.assertFalse(is_blank_page(inked))

    def test_ocr_page_cache_round_trip_ignores_missing_and_damaged_files(self) -> None:
        from app.parsers.ocr_engine import OcrPageCache

        with tempfile.TemporaryDirectory() as temporary:
            cache = OcrPageCache(directory=Path(temporary) / "ocr_cache")
            image = np.full((32, 24), 130, dtype=np.uint8)
            self.assertIsNone(cache.get(image))
            cache.put(image, ["Denklem: y = ax + b", "ümit"])
            self.assertEqual(cache.get(image), ["Denklem: y = ax + b", "ümit"])
            self.assertIsNone(cache.get(np.full((32, 24), 131, dtype=np.uint8)))
            for stored in cache.directory.glob("*.json"):
                stored.write_text("{broken", encoding="utf-8")
            self.assertIsNone(cache.get(image))

    def test_pdf_parser_collects_figure_nodes_from_embedded_images(self) -> None:
        import pymupdf as fitz

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ders.pdf"
            pdf = fitz.open()
            page = pdf.new_page()
            page.insert_text((72, 72), "Hafta 7: Doğrusal Regresyon", fontsize=18)
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 160, 120), False)
            pix.clear_with(90)
            page.insert_image(fitz.Rect(60, 100, 220, 220), stream=pix.tobytes("png"))
            pdf.save(path)
            pdf.close()

            ast = PDFParser().parse(path)
            self.assertEqual(len(ast.figures), 1)
            figure = ast.figures[0]
            self.assertEqual(figure.page, 1)
            self.assertEqual((figure.width_px, figure.height_px), (160, 120))
            self.assertEqual(figure.section, 0)
            self.assertNotEqual(figure.id, "")


if __name__ == "__main__":
    unittest.main()