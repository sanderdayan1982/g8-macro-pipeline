import ast
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import metals_fairvalue_g8 as M
import metals_provenance as P
import health_derivatives as H
from health_evidence import read_json

class Provenance(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.data=self.root/'data';self.data.mkdir()
        self.now=datetime(2026,10,4,20,tzinfo=timezone.utc)
        self.e=P.Evidence();self.e.anchor=date(2026,9,29)

    def inputs(self, metal):
        self.e.metal=metal
        keys=['price:XAU','BE10','DGS10','EFFR','NFA_DEBT','WRESBAL','WTREGEN','DTWEXBGS','REAL10'] if metal=='XAU' else ['price:XAG','price:XAU','REAL10','DTWEXBGS']
        for k in keys:
            self.e.record(k,pd.Series([1.,2.],index=pd.to_datetime(['2026-09-29','2026-10-01'])),'fixture','daily')

    def create_publication(self):
        for metal in ('XAU','XAG'):
            self.inputs(metal)
            (self.data/f'MFV_G8_{metal}.csv').write_text('DATE,PX\n20260929,1\n')
            (self.data/f'MFV_G8_walkforward_{metal}.csv').write_text('delta,score\n0.9,1\n')
        (self.data/'MFV_G8_state.json').write_text(json.dumps({'metals':{m:{'cot_as_of':'20260929'} for m in ('XAU','XAG')}}))
        proof=P.manifest(self.data,self.e,['XAU','XAG'])
        proof['generated_utc']='2026-10-04T19:00:00Z'
        (self.data/'_ingest/metals_provenance.json').write_text(json.dumps(proof))

    def test_quarterly_debt_never_requested_on_daily_failure(self):
        with patch.object(M,'_fetch_debt_to_penny',return_value=None),patch.object(M,'fetch_fred') as fred:
            with self.assertRaises(RuntimeError): M._fetch_debt_public()
            fred.assert_not_called()
        with patch.object(M,'_http_get') as http:
            for name in ('GFDEBTN','FDHBFIN'):
                with self.assertRaises(ValueError): M.fetch_fred(name)
            with self.assertRaises(ValueError): M.fetch_fred('DGS10',freq='q')
            http.assert_not_called()

    def test_old_annual_input_cannot_return(self):
        (self.data/'OFFICIAL_GOLD_DEMAND.csv').write_text('DATE,CUM_TONNES\n20260831,1\n')
        with patch.object(M,'DATA_DIR',str(self.data)):
            with self.assertRaises(RuntimeError): M.load_official_demand()

    def test_records_original_date_without_modifying_series(self):
        self.e.metal='XAU'
        raw=pd.Series([1.],index=pd.to_datetime(['2026-09-25']))
        self.assertIs(self.e.record('NFA_DEBT',raw,'Treasury','daily'),raw)
        self.assertEqual(self.e.inputs['XAU']['NFA_DEBT']['used_observation'],'2026-09-25')
        self.assertEqual(len(raw),1)

    def test_rejects_stale_and_unverified_inputs(self):
        self.inputs('XAU');self.e.validate('XAU')
        self.e.inputs['XAU']['NFA_DEBT']['used_observation']='2026-08-31'
        with self.assertRaises(ValueError): self.e.validate('XAU')
        self.inputs('XAU');self.e.inputs['XAU']['price:XAU']['publication_frequency']='unverified'
        with self.assertRaises(ValueError): self.e.validate('XAU')

    def test_partial_run_restores_every_previous_output(self):
        before={n:('original '+n).encode() for n in P.OUTPUTS}
        for n,v in before.items(): (self.data/n).write_bytes(v)
        def fail(name,*args):
            (self.data/f'MFV_G8_{name}.csv').write_text('partial valid CSV')
            return False
        with patch.object(M,'DATA_DIR',str(self.data)),patch.object(M,'build_metal',side_effect=fail),patch.object(sys,'argv',['metals']),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(M.main(),1)
        self.assertEqual(P.snapshot(self.data),before)
        self.assertEqual(read_json(self.data/'_ingest/metals_provenance.json')['status'],'ERROR')

    def test_bound_outputs_and_weekly_deadline(self):
        self.create_publication()
        item={'file':'MFV_G8_XAU.csv','status':'UNKNOWN'}
        H.metals(self.root,self.now,item,read_json);self.assertEqual(item['status'],'CURRENT')
        H.metals(self.root,datetime(2026,10,11,tzinfo=timezone.utc),item,read_json);self.assertEqual(item['status'],'LATE')
        (self.data/'MFV_G8_XAU.csv').write_text('DATE,PX\n20260929,999\n')
        H.metals(self.root,self.now,item,read_json);self.assertEqual(item['status'],'ERROR')

    def test_new_failure_invalidates_previous_verified_manifest(self):
        self.create_publication()
        p=self.data/'_ingest/latest/actions__job_metals.json';p.parent.mkdir()
        p.write_text(json.dumps({'written_utc':'2026-10-04T19:30:00Z','failed':[{'name':'metals_fairvalue'}]}))
        item={'file':'MFV_G8_state.json','status':'UNKNOWN'}
        H.metals(self.root,self.now,item,read_json);self.assertEqual(item['status'],'ERROR')

    def test_option_weekend_wait_and_overdue_are_distinct(self):
        # Real canonical files are read only; the clock and summary are fixed fixtures.
        doc={'latest_session':'2026-10-01','latest':{'EUR':{'ref':1}}}
        state={'last_success':'2026-10-01'}
        def read(p): return state if p.name=='state.json' else doc
        import build_options_summary as B
        folder=self.data/'options/canonical/2026-10-01';folder.mkdir(parents=True)
        for pair in B.CCY.values():
            for code in pair: (folder/(code+'.csv')).write_text('session\n2026-10-01\n')
        item={'file':'OPTIONS_SURFACE.json','status':'UNKNOWN'}
        with patch.object(B,'session_metrics',return_value=doc['latest']):
            H.options(self.root,self.now,item,read);self.assertEqual(item['status'],'PENDING')
            H.options(self.root,datetime(2026,10,5,22,tzinfo=timezone.utc),item,read);self.assertEqual(item['status'],'LATE')
            (folder/'6E.csv').unlink()
            H.options(self.root,self.now,item,read);self.assertEqual(item['status'],'ERROR')

    def test_cash_download_must_follow_latest_publication(self):
        import shutil
        shutil.copytree(ROOT/'sources',self.root/'sources')
        (self.data/'NZD_CASH_ON.csv').write_text('Date,Value\n2026-10-01,2.84\n')
        report={'fetch_detail':{'nzd':{'rc':0,'finished_utc':'2026-10-04T18:30:08Z','files':{'NZD_CASH_ON.csv':{'status':'WRITTEN','max_date':'20261001'},'NZD_BOND_10Y.csv':{'max_date':'20261001'}}}},'families':{'NZ-B2':{'download_kind':'FRESH','status':'NOOP','files':{'NZD_CASH_ON.csv':{'status':'NOOP','src_max':'20261001'}}}}}
        item={'file':'NZD_CASH_ON.csv','status':'UNKNOWN'}
        H.cash(self.root,self.now,item,lambda p:report);self.assertEqual(item['status'],'CURRENT')
        H.cash(self.root,datetime(2026,10,5,3,tzinfo=timezone.utc),item,lambda p:report);self.assertEqual(item['status'],'UNKNOWN')
        # HTTP success after release time does not prove the workbook was updated.
        report['fetch_detail']['nzd']['finished_utc']='2026-10-05T03:00:00Z'
        H.cash(self.root,datetime(2026,10,5,4,tzinfo=timezone.utc),item,lambda p:report);self.assertEqual(item['status'],'UNKNOWN')
        report['fetch_detail']['nzd']['files']['NZD_BOND_10Y.csv']['max_date']='20261002'
        H.cash(self.root,datetime(2026,10,5,4,tzinfo=timezone.utc),item,lambda p:report);self.assertEqual(item['status'],'CURRENT')

    def test_model_math_and_calibration_unchanged(self):
        # Compare original function text, independent of Python AST schema/version.
        # Acta P-9 (OK del propietario 6-oct-2026): load_slope solo cambia el RESPALDO de EFFR (FEDFUNDS mensual →
        # EFFR diario del NY Fed); la fórmula DGS10 − EFFR y el resto del modelo no cambian.
        # Acta B2 (SHADOW, 17-oct-2026): build_panel_xau, build_panel_xag y build_metal ensamblan además el panel
        # diario. asof_weekly, load_slope, forward_returns, evaluate_delta, calibrate_delta y cot_activation no cambian.
        # Acta U3 (OWNER, 18-oct-2026): build_metal unifica los umbrales de QUALITY=REVIEW con el panel de validación
        # institucional (var_ratio > 1.0, halflife > 156w, ic_8w < 0.10, hit_8w < 0.52); la matemática TVP no cambia.
        # t645u (OWNER 12-dic-2026): cot_activation retirada (sin multiplicador COT) y build_metal con
        # signal = z × risk_w y el gate de cointegración Engle-Granger en QUALITY.
        # t647u (OWNER 13-dic-2026): asof_weekly con publication_cutoff (también build_panel_xau / build_panel_xag, solo sus llamadas)
        expected={'asof_weekly': 'cc5c48a0980857d0789a995b241eb544c6ca8e75e3468fc9078f39fc8b038035', 'load_slope': '684844895cc4be3ae286437e888d6a1f8d1b01e5644aafb3ddf2d1dd5482b1d6', 'forward_returns': '8befbd22911e00b29c1d954d8c7e07531b31701fa8362d41b3a90ee29b1d7ea8', 'evaluate_delta': '2157aae522bd200d83e2242ec3716f0fea0702d701d3000221cbefe897ad47ed', 'calibrate_delta': 'f32662c7168d26e05b9c7b3d4fa8f4a861f0938703fa862856b9359d850892ee', 'build_panel_xau': '0bc2bb87c2e133ac42d3f29a052137992d959fde8b44e741bb2291f67c77d776', 'build_panel_xag': '960d6310ac548043cef4ec49405bf501d309e8658e71a7567624fe270fb54224', 'build_metal': '6182a4f693f76ec2c94223f6240f96556db36c34a0987802978280f9b12c0848'}
        source=(ROOT/'scripts/metals_fairvalue_g8.py').read_text()
        tree=ast.parse(source)
        actual={n.name:hashlib.sha256(ast.get_source_segment(source,n).encode()).hexdigest() for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in expected}
        self.assertEqual(actual,expected)

    def test_valid_review_signal_is_published_without_changing_quality(self):
        def review(name, tuesdays, delta, bridge, log):
            (self.data/f'MFV_G8_{name}.csv').write_text('DATE,PX\n20260929,2\n')
            (self.data/f'MFV_G8_walkforward_{name}.csv').write_text('delta,score\n0.9,-1\n')
            bridge[name]={'quality':'REVIEW','cot_as_of':'20260929'}
            return False  # existing build_metal reports quality, not execution success
        with patch.object(M,'DATA_DIR',str(self.data)),patch.object(M,'build_metal',side_effect=review),patch.object(P.Evidence,'validate',return_value={}),patch.object(sys,'argv',['metals']),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(M.main(),0)
        self.assertEqual(read_json(self.data/'MFV_G8_state.json')['metals']['XAU']['quality'],'REVIEW')
        self.assertEqual(read_json(self.data/'_ingest/metals_provenance.json')['status'],'VERIFIED')
