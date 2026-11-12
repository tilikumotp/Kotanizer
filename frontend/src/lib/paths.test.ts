import { describe, expect, it } from "vitest";
import { duplicateKey, fileName } from "./paths";

describe("fileName", () => {
  it("returns the last segment for backslash paths", () => {
    expect(fileName("C:\\Users\\ali\\ders notu.pdf")).toBe("ders notu.pdf");
  });

  it("returns the last segment for slash paths", () => {
    expect(fileName("C:/Users/ali/ders notu.pdf")).toBe("ders notu.pdf");
  });

  it("falls back to the input when it has no separator", () => {
    expect(fileName("rapor.docx")).toBe("rapor.docx");
  });

  it("treats files without extension as plain names", () => {
    expect(fileName("T:\\kitap\\hafta12")).toBe("hafta12");
  });
});

describe("duplicateKey", () => {
  it("is order independent", () => {
    expect(duplicateKey("C:\\a\\x.pdf", "C:\\b\\x.pdf")).toBe(duplicateKey("C:\\b\\x.pdf", "C:\\a\\x.pdf"));
  });

  it("keeps distinct pairs distinct", () => {
    const first = duplicateKey("C:\\a\\x.pdf", "C:\\b\\x.pdf");
    const second = duplicateKey("C:\\a\\y.pdf", "C:\\b\\y.pdf");
    expect(first).not.toBe(second);
  });

  it("matches the backend recommendation lookup built in App", () => {
    const key = duplicateKey("C:\\a\\v1.docx", "C:\\a\\v2.docx");
    expect(key).toBe("C:\\a\\v1.docx\u0000C:\\a\\v2.docx");
  });
});
