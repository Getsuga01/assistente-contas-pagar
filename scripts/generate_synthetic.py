#!/usr/bin/env python3
"""Generate synthetic test cases for Assistente Contas a Pagar evaluation."""

import json
import random
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from pathlib import Path
import argparse


# CNPJ generator
def generate_cnpj() -> str:
    """Generate a valid CNPJ."""
    def calc_digit(digits):
        weights = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        total = sum(int(d) * w for d, w in zip(digits, weights))
        remainder = total % 11
        return 0 if remainder < 2 else 11 - remainder
    
    base = [random.randint(0, 9) for _ in range(12)]
    d1 = calc_digit(base)
    base.append(d1)
    d2 = calc_digit(base)
    base.append(d2)
    return ''.join(map(str, base))


def format_cnpj(cnpj: str) -> str:
    """Format CNPJ with punctuation."""
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


def generate_nfe_xml(cnpj_emit: str, cnpj_dest: str, value: float, nfe_number: str) -> str:
    """Generate a minimal valid NF-e XML."""
    issue_date = datetime.now() - timedelta(days=random.randint(1, 30))
    items = []
    for i in range(random.randint(1, 5)):
        qty = round(random.uniform(1, 100), 2)
        unit_price = round(random.uniform(10, 500), 2)
        items.append({
            "cProd": f"PROD{random.randint(1000, 9999)}",
            "xProd": f"Produto {random.randint(1, 100)}",
            "qCom": f"{qty:.2f}",
            "vUnCom": f"{unit_price:.2f}",
            "vProd": f"{round(qty * unit_price, 2):.2f}"
        })
    
    total = sum(float(item["vProd"]) for item in items)
    
    items_xml = "\n".join([
        f'<det nItem="{i+1}">'
        f'<prod>'
        f'<cProd>{item["cProd"]}</cProd>'
        f'<xProd>{item["xProd"]}</xProd>'
        f'<qCom>{item["qCom"]}</qCom>'
        f'<vUnCom>{item["vUnCom"]}</vUnCom>'
        f'<vProd>{item["vProd"]}</vProd>'
        f'</prod>'
        f'</det>'
        for i, item in enumerate(items)
    )
    
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe versao="4.00" Id="NFe{cnpj_emit}{nfe_number.zfill(9)}">
      <ide>
        <cUF>35</cUF>
        <cNF>{random.randint(10000000, 99999999)}</cNF>
        <natOp>VENDA</natOp>
        <mod>55</mod>
        <serie>1</serie>
        <nNF>{nfe_number}</nNF>
        <dhEmi>{datetime.now().isoformat()}</dhEmi>
        <tpNF>1</tpNF>
        <idDest>1</idDest>
        <cMunFG>3550308</cMunFG>
        <tpImp>1</tpImp>
        <tpEmis>1</tpEmis>
        <cDV>{random.randint(0, 9)}</cDV>
        <tpAmb>2</tpAmb>
        <finNFe>1</finNFe>
        <indFinal>1</indFinal>
        <indPres>1</indPres>
        <procEmi>0</procEmi>
        <verProc>1.0</verProc>
      </ide>
      <emit>
        <CNPJ>{cnpj_emit}</CNPJ>
        <xNome>Empresa Emitente {cnpj_emit[:8]}</xNome>
        <enderEmit>
          <xLgr>Rua das Flores</xLgr>
          <nro>123</nro>
          <xBairro>Centro</xBairro>
          <cMun>3550308</cMun>
          <xMun>Sao Paulo</xMun>
          <UF>SP</UF>
          <CEP>01000000</CEP>
          <cPais>1058</cPais>
          <xPais>BRASIL</xPais>
        </enderEmit>
        <IE>123456789</IE>
        <CRT>3</CRT>
      </emit>
      <dest>
        <CNPJ>{cnpj_dest}</CNPJ>
        <xNome>Empresa Destinataria {cnpj_dest[:8]}</xNome>
        <enderDest>
          <xLgr>Av. Paulista</xLgr>
          <nro>1000</nro>
          <xBairro>Bela Vista</xBairro>
          <cMun>3550308</cMun>
          <xMun>Sao Paulo</xMun>
          <UF>SP</UF>
          <CEP>01310000</CEP>
          <cPais>1058</cPais>
          <xPais>BRASIL</xPais>
        </enderDest>
        <indIEDest>1</indIEDest>
        <IE>987654321</IE>
      </dest>
      {"".join([f'''
      <det nItem="{i+1}">
        <prod>
          <cProd>{item["cProd"]}</cProd>
          <xProd>{item["xProd"]}</xProd>
          <qCom>{item["qCom"]}</qCom>
          <vUnCom>{item["vUnCom"]}</vUnCom>
          <vProd>{item["vProd"]}</vProd>
        </prod>
      </det>''' for i, item in enumerate([
          {"cProd": f"PROD{random.randint(1000, 9999)}", "xProd": f"Produto {random.randint(1, 100)}", "qCom": f"{random.uniform(1, 100):.2f}", "vUnCom": f"{random.uniform(10, 500):.2f}", "vProd": f"{round(random.uniform(1, 100) * random.uniform(10, 500), 2):.2f}"}
          for _ in range(random.randint(1, 5))
      ]))}
      </det>
      <total>
        <ICMSTot>
          <vBC>0.00</vBC>
          <vICMS>0.00</vICMS>
          <vICMSDeson>0.00</vICMSDeson>
          <vFCP>0.00</vFCP>
          <vBCST>0.00</vBCST>
          <vST>0.00</vST>
          <vFCPST>0.00</vFCPST>
          <vFCPSTRet>0.00</vFCPSTRet>
          <vProd>{total:.2f}</vProd>
          <vFrete>0.00</vFrete>
          <vSeg>0.00</vSeg>
          <vDesc>0.00</vDesc>
          <vII>0.00</vII>
          <vIPI>0.00</vIPI>
          <vIPIDevol>0.00</vIPIDevol>
          <vPIS>0.00</vPIS>
          <vCOFINS>0.00</vCOFINS>
          <vOutro>0.00</vOutro>
          <vNF>{total:.2f}</vNF>
          <vTotTrib>0.00</vTotTrib>
        </ICMSTot>
      </total>
    </infNFe>
  </NFe>
</nfeProc>'''


def generate_boleto_pdf_base64(value: float, due_date: str) -> str:
    """Generate a simple boleto PDF as base64 (mock)."""
    import base64
    # In reality, would generate actual PDF. For tests, return minimal base64.
    content = f"""Boleto
Valor: {value:.2f}
Vencimento: {due_date}
Nosso Numero: {random.randint(10000000, 99999999)}
Linha Digitavel: {random.randint(10000000000000000000000000000000000000000000000000, 99999999999999999999999999999999999999999999999999)}
"""
    return base64.b64encode(content.encode()).decode()


def generate_test_case(category: str, case_id: int) -> dict:
    """Generate a single test case."""
    cnpj_emit = generate_cnpj()
    cnpj_dest = generate_cnpj()
    nfe_number = str(random.randint(100000000, 999999999))
    value = round(random.uniform(100, 50000), 2)
    
    base_case = {
        "id": f"test_{category}_{case_id:03d}",
        "category": category,
        "email_raw": f"From: fornecedor@empresa.com\nSubject: NF-e {random.randint(100000, 999999)}\n\nSegue NF-e em anexo.",
        "attachments": [
            {
                "filename": f"nfe_{random.randint(100000, 999999)}.xml",
                "content": generate_nfe_xml(cnpj_emit, "12345678000199", random.uniform(100, 50000), str(random.randint(100000000, 999999999)))
            }
        ],
        "expected": {
            "category": category,
            "should_approve": False,
            "expected_findings": [],
        }
    }
    
    if category == "valid_match":
        # Valid NF-e + matching ERP order
        base_case["attachments"].append({
            "filename": f"boleto_{random.randint(100000, 999999)}.pdf",
            "content": "base64_pdf_content"
        })
        base_case["expected"]["should_approve"] = True
        base_case["expected"]["erp_match"] = True
        
    elif category == "validation_failure":
        # Invalid NF-e (invalid CNPJ, wrong totals, etc.)
        base_case["attachments"][0]["content"] = base_case["attachments"][0]["content"].replace("12345678000199", "00000000000000")
        base_case["expected"]["should_approve"] = False
        base_case["expected"]["validation_failed"] = True
        base_case["expected"]["expected_findings"] = ["CNPJ inválido", "Totais divergentes"]
        
    elif category == "no_erp_match":
        # Valid NF-e but no ERP match
        base_case["attachments"][0]["content"] = base_case["attachments"][0]["content"].replace("12345678000199", "99999999000199")
        base_case["expected"]["should_approve"] = False
        base_case["expected"]["no_erp_match"] = True
        
    elif category == "ambiguous_match":
        # Multiple ERP matches with similar scores
        base_case["expected"]["should_approve"] = False
        base_case["expected"]["ambiguous_match"] = True
        
    elif category == "boleto_error":
        # Boleto parsing fails
        base_case["attachments"].append({
            "filename": f"boleto_{random.randint(100000, 999999)}.pdf",
            "content": "invalid_pdf_content"
        })
        base_case["expected"]["should_approve"] = False
        base_case["expected"]["boleto_error"] = True
        
    elif category == "rejection":
        # Valid but human rejects
        base_case["attachments"].append({
            "filename": f"boleto_{random.randint(100000, 999999)}.pdf",
            "content": "base64_pdf_content"
        })
        base_case["expected"]["should_approve"] = False
        base_case["expected"]["human_rejection"] = True
    
    return base_case


def generate_all_cases(output_path: str, total: int = 100):
    """Generate all test cases."""
    categories = {
        "valid_match": 40,
        "validation_failure": 20,
        "no_erp_match": 15,
        "ambiguous_match": 10,
        "boleto_error": 10,
        "rejection": 5,
    }
    
    cases = []
    case_id = 1
    for category, count in categories.items():
        for i in range(count):
            cases.append(generate_test_case(category, case_id))
            case_id += 1
    
    # Shuffle
    random.shuffle(cases)
    
    # Save as JSONL
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        for case in cases:
            f.write(json.dumps(case, ensure_ascii=False) + '\n')
    
    print(f"Generated {len(cases)} test cases to {output_path}")
    
    # Print distribution
    from collections import Counter
    dist = Counter(c["category"] for c in cases)
    print("\nDistribution:")
    for cat, count in dist.items():
        print(f"  {cat}: {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic test cases")
    parser.add_argument("-o", "--output", default="tests/synthetic/test_cases.jsonl", help="Output file path")
    parser.add_argument("-n", "--total", type=int, default=100, help="Total number of cases")
    args = parser.parse_args()
    
    generate_all_cases(args.output, args.total)