"""Generates synthetic sample contracts (fictional parties) for demos, tests and evaluation."""
import sys
from pathlib import Path
from docx import Document

OUT = Path(__file__).resolve().parent

NDA = [
 ("title", "MUTUAL NON-DISCLOSURE AGREEMENT"),
 ("p", "This Mutual Non-Disclosure Agreement (the \"Agreement\") is entered into as of March 1, 2025 (the \"Effective Date\") by and between Northwind Analytics Pvt. Ltd., a company incorporated in India (\"Northwind\"), and Bluepeak Robotics Inc., a Delaware corporation (\"Bluepeak\"). Each is a \"Party\" and together the \"Parties\"."),
 ("h", "1. Definition of Confidential Information"),
 ("p", "\"Confidential Information\" means all non-public technical, financial and business information disclosed by one Party (the \"Disclosing Party\") to the other Party (the \"Receiving Party\"), whether orally or in writing, that is marked confidential or would reasonably be understood to be confidential, including trade secrets, source code, product roadmaps and customer lists."),
 ("h", "2. Exclusions"),
 ("p", "Confidential Information does not include information that (a) is or becomes publicly available without breach of this Agreement; (b) was already known to the Receiving Party; (c) is independently developed without use of the Disclosing Party's information; or (d) is rightfully received from a third party without restriction."),
 ("h", "3. Obligations of the Receiving Party"),
 ("p", "The Receiving Party shall hold the Confidential Information in strict confidence, shall use it solely to evaluate a potential business relationship between the Parties, and shall not disclose it to any third party other than its employees and advisers who need to know it and are bound by equivalent obligations. The Receiving Party shall protect the Confidential Information with at least the same degree of care it uses for its own confidential information, and no less than reasonable care."),
 ("h", "4. Compelled Disclosure"),
 ("p", "If the Receiving Party is required by law or court order to disclose Confidential Information, it shall give the Disclosing Party prompt written notice, within five (5) business days of receiving the demand, so that the Disclosing Party may seek a protective order."),
 ("h", "5. Term and Termination"),
 ("p", "This Agreement remains in effect for a period of two (2) years from the Effective Date. Either Party may terminate this Agreement at any time by giving thirty (30) days' written notice to the other Party. The confidentiality obligations in this Agreement survive for three (3) years after termination or expiry."),
 ("h", "6. Return of Materials"),
 ("p", "Within fifteen (15) days after a written request, the Receiving Party shall return or destroy all Confidential Information and certify the destruction in writing."),
 ("h", "7. Remedies"),
 ("p", "Each Party acknowledges that breach of this Agreement may cause irreparable harm for which damages are not an adequate remedy, and that the Disclosing Party may seek injunctive relief in addition to any other remedy."),
 ("h", "8. Governing Law and Disputes"),
 ("p", "This Agreement is governed by the laws of India, without regard to conflict-of-law principles. The Parties shall first attempt to resolve any dispute through good-faith negotiation for thirty (30) days. Failing that, the dispute shall be finally settled by arbitration in Bengaluru, India, and the courts of Bengaluru shall have exclusive jurisdiction for interim relief."),
 ("h", "9. Entire Agreement"),
 ("p", "This Agreement is the entire agreement between the Parties on its subject matter and supersedes all prior discussions. It may be amended only in writing signed by both Parties. If any provision is held unenforceable, the remaining provisions remain in full force. No waiver of any right is effective unless in writing."),
 ("p", "Signed by: Anita Rao, Director, Northwind Analytics Pvt. Ltd.   Contact: anita.rao@northwind.example, +91 98765 43210."),
 ("p", "Signed by: Daniel Weiss, CEO, Bluepeak Robotics Inc."),
]

def service(version):
    v2 = version == 2
    return [
 ("title", "MASTER SERVICES AGREEMENT"),
 ("p", "This Master Services Agreement (the \"Agreement\") is made as of " + ("June 1, 2025" if v2 else "January 15, 2025") + " by and between Helios Cloud Services Ltd. (\"Provider\") and Greenfield Retail Pvt. Ltd. (\"Client\")."),
 ("h", "1. Services"),
 ("p", "Provider shall perform the cloud hosting and support services described in each Statement of Work (the \"Services\"). Provider shall perform the Services with reasonable skill and care and in accordance with the service levels in Schedule A."),
 ("h", "2. Fees and Payment"),
 ("p", ("Client shall pay all invoices within ten (10) days of receipt. " if v2 else "Client shall pay all invoices within thirty (30) days of receipt. ") + "The monthly fee is USD 12,000. " + ("Late amounts bear a late fee of 3% per month, and Provider may suspend the Services without notice if any invoice is overdue. All fees are non-refundable." if v2 else "Late amounts bear interest at 1% per month.")),
 ("h", "3. Term and Renewal"),
 ("p", "The initial term is " + ("three (3) years" if v2 else "one (1) year") + " from the effective date. This Agreement will automatically renew for successive terms of equal length unless a Party gives written notice of non-renewal at least " + ("ninety (90)" if v2 else "thirty (30)") + " days before the end of the then-current term."),
 ("h", "4. Termination"),
 ("p", ("Provider may terminate this Agreement at any time at its sole discretion without cause and without prior notice. Client may terminate only for material breach that remains uncured." if v2 else "Either Party may terminate this Agreement for material breach if the breach is not cured within thirty (30) days of written notice. Either Party may terminate for convenience on sixty (60) days' written notice.")),
 ("h", "5. Intellectual Property"),
 ("p", ("Client hereby assigns to Provider all right, title and interest in any materials, including pre-existing materials, that Client supplies or that are created in connection with the Services." if v2 else "Each Party retains ownership of its pre-existing intellectual property. Provider grants Client a non-exclusive licence to use deliverables created for Client under a Statement of Work.")),
 ("h", "6. Confidentiality"),
 ("p", "Each Party shall keep the other Party's Confidential Information confidential " + ("in perpetuity" if v2 else "during the term and for three (3) years after") + ", except for information that is publicly available or required to be disclosed by law."),
 ("h", "7. Data Protection"),
 ("p", ("Provider may share Client's personal data with its affiliates and third-party partners for any business purpose." if v2 else "Provider shall process personal data only on Client's documented instructions in compliance with applicable data protection law, and shall notify Client of any personal data breach within forty-eight (48) hours.")),
 ("h", "8. Warranties and Disclaimer"),
 ("p", ("The Services are provided \"AS IS\". Provider disclaims all warranties, including merchantability and fitness for a particular purpose." if v2 else "Provider warrants that the Services will be performed in a professional manner and will not infringe third-party rights. Except as stated, all implied warranties are disclaimed.")),
 ("h", "9. Indemnification"),
 ("p", ("Client shall indemnify and hold harmless Provider against all losses, claims, damages and attorney's fees arising out of or relating to the Services, without limit." if v2 else "Each Party shall indemnify the other against third-party claims arising from its gross negligence or wilful misconduct, subject to Section 10.")),
 ("h", "10. Limitation of Liability"),
 ("p", ("Provider shall not be liable for any damages whatsoever. Client's liability is unlimited." if v2 else "Except for gross negligence, fraud and breach of confidentiality, each Party's total liability under this Agreement shall not exceed the fees paid in the twelve (12) months preceding the claim. Neither Party is liable for consequential damages.")),
 ("h", "11. Force Majeure"),
 ("p", "Neither Party is liable for delay caused by events beyond its reasonable control, including natural disasters, strikes and pandemics, provided that payment obligations are not excused. If such an event lasts more than sixty (60) days either Party may terminate."),
 ("h", "12. Governing Law and Disputes"),
 ("p", ("This Agreement is governed by the laws of the State of Delaware, USA. Any dispute shall be resolved by binding arbitration in Wilmington, Delaware, and Client waives any right to a jury trial or class action." if v2 else "This Agreement is governed by the laws of India. The courts of Mumbai shall have exclusive jurisdiction. The Parties shall first try mediation for thirty (30) days.")),
 ("h", "13. Changes"),
 ("p", ("Provider reserves the right to modify this Agreement or the fees at any time by posting an update." if v2 else "Any amendment must be in writing and signed by both Parties.")),
 ("p", "Notices: legal@helios.example. Provider's registered PAN: ABCDE1234F."),
 ]

EMP = [
 ("title", "EMPLOYMENT AGREEMENT"),
 ("p", "This Employment Agreement is made on 10 April 2025 between Orbit Software Pvt. Ltd. (the \"Company\") and Meera Nair (the \"Employee\")."),
 ("h", "1. Position and Salary"),
 ("p", "The Employee is appointed as Senior Software Engineer. The Company shall pay a gross annual salary of INR 2,400,000, payable monthly in arrears. The Employee shall serve a probation period of six (6) months."),
 ("h", "2. Termination"),
 ("p", "After probation, either party may terminate this Agreement by giving ninety (90) days' written notice. The Company may terminate immediately for misconduct. During probation, the Company may terminate without notice."),
 ("h", "3. Confidentiality"),
 ("p", "The Employee shall keep all confidential information of the Company secret during and after employment, indefinitely."),
 ("h", "4. Intellectual Property"),
 ("p", "The Employee hereby assigns to the Company all intellectual property created during employment, including inventions made outside working hours and any pre-existing work used in the Company's business."),
 ("h", "5. Non-Compete and Non-Solicitation"),
 ("p", "For a period of two (2) years after termination, the Employee shall not engage in any competing business anywhere in India. For eighteen (18) months the Employee shall not solicit the Company's employees or customers."),
 ("h", "6. Governing Law"),
 ("p", "This Agreement is governed by the laws of India. Courts at Pune have exclusive jurisdiction. Employee contact: meera.nair@example.com, Aadhaar 2345 6789 0123."),
]

def write_docx(name, items):
    d = Document()
    for kind, text in items:
        if kind == "title":
            d.add_heading(text, level=0)
        elif kind == "h":
            d.add_heading(text, level=2)
        else:
            d.add_paragraph(text)
    d.save(OUT / name)

def write_pdf(name, items):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from xml.sax.saxutils import escape
    ss = getSampleStyleSheet()
    story = []
    for kind, text in items:
        style = ss["Title"] if kind == "title" else ss["Heading3"] if kind == "h" else ss["BodyText"]
        story += [Paragraph(escape(text), style), Spacer(1, 6)]
    SimpleDocTemplate(str(OUT / name), pagesize=A4).build(story)

if __name__ == "__main__":
    write_docx("Mutual_NDA_Northwind_Bluepeak.docx", NDA)
    write_pdf("Master_Services_Agreement_v1.pdf", service(1))
    write_docx("Master_Services_Agreement_v2_Draft.docx", service(2))
    write_pdf("Employment_Agreement_Meera_Nair.pdf", EMP)
    print("samples written to", OUT)
