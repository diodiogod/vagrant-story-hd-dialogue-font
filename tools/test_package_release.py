"""Release contract checks against the actual edition assets and ZIPs."""
import copy
import re
import unittest
import zipfile
from unittest.mock import patch
from package_release import ROOT, accepts_android, build, digest, edition_files, read_json, validate


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest, cls.selection, cls.editions = validate()
        cls.report = build()
        cls.art_updates = {a['filename']:a['sha256'] for a in read_json(ROOT/'docs/editing-records-v0.12.json')['assets']}

    def test_shared_fonts_extend_reviewed_v06_without_changing_existing_fonts(self):
        prior = read_json(ROOT/'docs/v0.6/verification.json')
        reference = {r['filename']:r['sha256'] for r in prior['files']
                     if '-A4CF47DD968DAA08-' not in r['filename']}
        self.assertEqual(101,len(reference))
        self.assertTrue(all(self.editions['fonts'][n]==h for n,h in reference.items()))
        added = {a['filename']:a['sha256'] for a in read_json(ROOT/'docs/editing-records-v0.11.json')['assets']}
        self.assertEqual(15,len(added))
        self.assertFalse(set(reference)&set(added))
        self.assertEqual(reference|added,self.editions['fonts'])
        self.assertEqual(116,len(self.editions['fonts']))

    def test_art_is_only_the_reviewed_optional_rectangles(self):
        optional = set(self.editions['ui-art'])-set(self.editions['fonts'])
        self.assertEqual(65,len(optional))
        self.assertEqual(2,sum('-A4CF47DD968DAA08-' in n for n in optional))
        self.assertEqual(1,sum('-A9FBF4E578AF475A-' in n for n in optional))
        for name, value in self.editions['fonts'].items():
            self.assertEqual(value,self.editions['ui-art'][name])

    def test_all_archives_have_exact_selected_assets(self):
        for record in self.report['archives']:
            with self.subTest(archive=record['name']), zipfile.ZipFile(ROOT/'release-assets'/record['name']) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()),len(set(z.namelist())))
                images = {n.rsplit('/',1)[-1]:digest(z.read(n)) for n in z.namelist() if n.endswith('.png')}
                self.assertEqual(self.editions[record['edition']],images)
                if record['platform']=='android':
                    self.assertEqual(len(images),len(z.namelist()))
                    self.assertTrue(all(accepts_android(n) for n in z.namelist()))
                else:
                    self.assertEqual(len(images)+2,len(z.namelist()))
                    self.assertTrue(all(n.startswith('SLUS-01040/') for n in z.namelist()))
                    self.assertIn(self.selection['editions'][record['edition']]['name'],z.read('SLUS-01040/ABOUT.txt').decode())

    def test_android_approval_does_not_carry_over_to_changed_payload(self):
        art = next(r for r in self.report['archives'] if r['edition']=='ui-art' and r['platform']=='android')
        device = self.manifest['android']
        if device['current_payload_device_tested']:
            self.assertEqual(device['tested_archive_sha256'],art['sha256'])
            self.assertEqual(device['tested_pack_fingerprint'],art['pack_fingerprint'])
        else:
            self.assertNotEqual(device['tested_pack_fingerprint'],art['pack_fingerprint'])
            self.assertFalse(self.manifest['badge_artwork']['android_tested'])

    def test_android_import_report_describes_current_payload(self):
        report = read_json(ROOT/'verification-android-import.json')
        self.assertEqual(self.manifest['pack_fingerprint'],report['pack_fingerprint'])
        self.assertEqual(self.manifest['pngs'],report['matching_texture_entries'])
        self.assertEqual(self.manifest['editions'],report['editions'])
        self.assertEqual(self.manifest['android']['current_payload_device_tested'],
                         report['current_payload_device_tested'])

    def test_badges_are_art_only_and_have_correct_category_mappings(self):
        record = read_json(ROOT/'docs/editing-records-v0.8.json')
        assets = {r['name']:r for r in record['assets']}
        expected = {'dagger':[80,96,16,16], 'sword':[144,96,16,16],
                    'great-sword':[160,96,16,16], 'polearm':[96,96,16,16],
                    'crossbow':[48,112,16,16], 'shield':[64,112,16,16],
                    'grips-category':[152,128,16,16], 'shield-category':[168,128,16,16]}
        for name, rect in expected.items():
            self.assertEqual(rect,assets[name]['native_rect'])
        for asset in assets.values():
            self.assertIn(asset['filename'],self.selection['groups']['ui-art'])
            self.assertNotIn(asset['filename'],self.editions['fonts'])
            self.assertEqual(asset['master_sha256'],digest((ROOT/asset['master']).read_bytes()))

    def test_current_menu_artwork_matches_preserved_masters_and_rendered_pack(self):
        record = read_json(ROOT/'docs/editing-records-v0.9.json')
        assets = {r['name']:r for r in record['assets']}
        self.assertEqual(44,len(assets))
        expected = {'short-grip':[0,112,16,16], 'long-grip':[16,112,16,16],
                    'polearm-grip':[32,112,16,16], 'crossbow-bolt':[224,96,16,16],
                    'heavy-mace':[208,96,16,16], 'badge-eqp':[96,128,16,16],
                    'badge-set':[80,128,16,16], 'attention-exclamation':[152,17,7,12]}
        for name,rect in expected.items():
            self.assertEqual(rect,assets[name]['native_rect'])
        self.assertEqual([152,17,8,12],assets['attention-exclamation']['registration_rect'])
        self.assertEqual(2,assets['attention-exclamation']['source_page'])
        for asset in assets.values():
            with self.subTest(asset=asset['name']):
                self.assertEqual(self.art_updates.get(asset['filename'],asset['sha256']),self.editions['ui-art'][asset['filename']])
                self.assertNotIn(asset['filename'],self.editions['fonts'])
                self.assertEqual(asset['master_sha256'],digest((ROOT/asset['master']).read_bytes()))
        evidence = read_json(ROOT/'docs/evidence/ui-art-rendered-v0.9.json')
        self.assertEqual(read_json(ROOT/'docs/v0.9/verification.json')['pack_fingerprint'],evidence['pack_fingerprint'])
        self.assertEqual('passed',evidence['status'])
        self.assertEqual(0,evidence['changed_pixels_outside_artwork'])
        self.assertEqual(set(assets),{r['name'] for r in evidence['samples']})

    def test_previous_artwork_and_fonts_stay_unchanged_outside_category_updates(self):
        prior = read_json(ROOT/'docs/v0.8/verification.json')
        before = {r['filename']:r['sha256'] for r in prior['files']}
        after = self.editions['ui-art']
        results = {a['filename'] for a in read_json(ROOT/'docs/editing-records-v0.11.json')['assets']}
        self.assertEqual(45,len(set(after)-set(before)-results))
        replaced = {n for n,h in before.items() if after[n]!=h}
        self.assertEqual(4,len(replaced))
        self.assertTrue(all('-152-128-16x16-' in n or '-168-128-16x16-' in n for n in replaced))
        self.assertTrue(all(before[n]==h for n,h in self.editions['fonts'].items() if n in before))

    def test_two_blue_icons_use_version_one_and_preserve_every_v09_texture(self):
        record = read_json(ROOT/'docs/editing-records-v0.10.json')
        self.assertEqual(1,record['selected_version'])
        expected = {
            'item-000-096':('item-000-096 v1.png',[0,96,16,16],
                            '4c496e39c176ceaf7920047df2fa235a555e96fe463c5c72db97ce9ac0b898b5'),
            'item-064-096':('item-064-096v1.png',[64,96,16,16],
                            '8c1d2e07fb2e1ba4fd9b0c3bd68b9780d330ddc48030e32d99aa2e3e3f5be21c')}
        assets = {a['source_id']:a for a in record['assets']}
        self.assertEqual(set(expected),set(assets))
        rejected = {a['sha256'] for a in record['excluded_version_two']}
        self.assertEqual(2,len(rejected))
        for key,(name,rect,master_hash) in expected.items():
            asset = assets[key]
            self.assertEqual('assets/sources/ui-art-v0.10/'+name,asset['master'])
            self.assertEqual(rect,asset['native_rect'])
            self.assertEqual(1,asset['selected_version'])
            self.assertFalse(asset['usage_confirmed'])
            self.assertEqual(master_hash,digest((ROOT/asset['master']).read_bytes()))
            self.assertNotIn(master_hash,rejected)
            self.assertEqual(asset['sha256'],self.editions['ui-art'][asset['filename']])
            self.assertNotIn(asset['filename'],self.editions['fonts'])
        prior = {r['filename']:r['sha256'] for r in read_json(ROOT/'docs/v0.9/verification.json')['files']}
        self.assertEqual(161,len(prior))
        self.assertTrue(all(self.editions['ui-art'][n]==self.art_updates.get(n,h) for n,h in prior.items()))
        v010 = {r['filename']:r['sha256'] for r in read_json(ROOT/'docs/v0.10/verification.json')['files']}
        self.assertEqual({a['filename'] for a in assets.values()},set(v010)-set(prior))
        self.assertTrue(all(self.editions['ui-art'][n]==self.art_updates.get(n,h) for n,h in v010.items()))
        evidence = read_json(ROOT/'docs/evidence/ui-art-rendered-v0.10.json')
        self.assertEqual(read_json(ROOT/'docs/v0.10/verification.json')['pack_fingerprint'],evidence['pack_fingerprint'])
        self.assertEqual(0,evidence['changed_pixels_outside_artwork'])
        self.assertEqual({(n,z) for n in expected for z in [1,2]},
                         {(s['name'],s['zoom']) for s in evidence['samples']})

    def test_edition_misclassification_is_rejected(self):
        wrong = copy.deepcopy(self.selection)
        body = next(n for n in wrong['groups']['ui-art'] if '-A9FBF4E578AF475A-' in n)
        wrong['groups']['ui-art'].remove(body)
        wrong['groups']['fonts'].append(body)
        with self.assertRaises(ValueError):
            edition_files(self.manifest,wrong)

    def test_missing_and_duplicated_assets_are_rejected(self):
        missing = copy.deepcopy(self.selection)
        missing['groups']['fonts'].pop()
        duplicate = copy.deepcopy(self.selection)
        duplicate['groups']['fonts'].append(duplicate['groups']['ui-art'][0])
        for wrong in (missing,duplicate):
            with self.assertRaises(ValueError):
                edition_files(self.manifest,wrong)

    def test_android_rejects_wrappers_nested_paths_and_settings(self):
        name = next(iter(self.editions['fonts']))
        good = 'textures/SLUS-01040/replacements/'+name
        self.assertTrue(accepts_android(good))
        for bad in ['Wrapper/'+good,good.removeprefix('textures/'),
                    'textures/SLUS-01040/config.yaml',
                    'textures/SLUS-01040/replacements/../'+name,
                    'textures/SLUS-01040/replacements/nested/'+name]:
            self.assertFalse(accepts_android(bad),bad)

    def test_switching_requires_removal_of_old_art(self):
        old_art = self.editions['ui-art']
        imported_fonts = dict(old_art,**self.editions['fonts'])
        self.assertEqual(181,len(imported_fonts))
        self.assertNotEqual(imported_fonts,self.editions['fonts'])
        for name in self.selection['groups']['ui-art']:
            imported_fonts.pop(name)
        self.assertEqual(imported_fonts,self.editions['fonts'])
        old_v06 = {r['filename']:r['sha256'] for r in read_json(ROOT/'docs/v0.6/verification.json')['files']}
        self.assertEqual(118,len(dict(old_v06,**self.editions['fonts'])))
        self.assertEqual(116,len(dict(self.editions['fonts'])))

    def test_results_fonts_are_shared_and_match_the_final_rendered_pack(self):
        record = read_json(ROOT/'docs/editing-records-v0.11.json')
        assets = {a['filename']:a for a in record['assets']}
        self.assertEqual(15,len(assets))
        self.assertEqual({0,1,2},{a['page'] for a in assets.values()})
        for page in range(3):
            self.assertEqual(5,sum(a['page']==page for a in assets.values()))
        prior = {r['filename']:r['sha256'] for r in read_json(ROOT/'docs/v0.10/verification.json')['files']}
        v011 = read_json(ROOT/'docs/v0.11/verification.json')
        self.assertEqual(set(assets),{r['filename'] for r in v011['files']}-set(prior))
        for name,asset in assets.items():
            self.assertIn(name,self.selection['groups']['fonts'])
            self.assertNotIn(name,self.selection['groups']['ui-art'])
            self.assertEqual(asset['sha256'],self.editions['fonts'][name])
            self.assertEqual(asset['sha256'],self.editions['ui-art'][name])
        for master in record['masters']:
            self.assertEqual(master['sha256'],digest((ROOT/master['path']).read_bytes()))
        evidence = read_json(ROOT/'docs/evidence/results-rendered-v0.11.json')
        self.assertEqual(v011['pack_fingerprint'],evidence['pack_fingerprint'])
        self.assertEqual(v011['editions']['fonts']['pack_fingerprint'],evidence['font_pack_fingerprint'])
        initial = evidence['original_to_initial_hd']
        final = evidence['initial_to_corrected_hd']
        self.assertEqual(0,initial['changed_pixels_outside_text_regions'])
        self.assertEqual(0,final['changed_pixels_outside_rank_heading'])
        self.assertEqual({r['filename']:r['sha256'] for r in v011['files']},{r['filename']:r['sha256'] for r in final['pack_files']})
        self.assertEqual(final['frame_hashes']['corrected_hd'],digest((ROOT/evidence['comparison_images']['hd']).read_bytes()))
        self.assertEqual(initial['frame_hashes']['original'],digest((ROOT/evidence['comparison_images']['original']).read_bytes()))
        self.assertEqual(21,len(record['rank_words']))
        self.assertTrue(record['original_wording'])
        self.assertFalse(record['external_font_substitution'])
        self.assertFalse(record['tone_correction']['new_generation'])
        self.assertTrue(all(m['full_surround_clipped_pixels']==0 for m in record['complete_surround_checks']))
        self.assertFalse(evidence['android_device_tested'])
        self.assertFalse(self.manifest['android']['current_payload_device_tested'])

    def test_readme_downloads_match_built_archives(self):
        text = (ROOT/'README.md').read_text(encoding='utf-8')
        links = re.findall(r'/releases/download/v'+re.escape(self.manifest['package_version'])+r'-beta/([^\s)]+\.zip)',text)
        self.assertEqual(sorted(r['name'] for r in self.report['archives']),sorted(links))

    def test_v012_contains_only_the_four_selected_artwork_changes(self):
        record = read_json(ROOT/'docs/editing-records-v0.12.json')
        assets = {a['name']:a for a in record['assets']}
        expected = {'dpad':[184,160,30,30], 'balloon-dot':[90,18,5,5],
                    'large-timing-exclamation':[192,0,22,32], 'attention-exclamation':[152,17,7,12]}
        self.assertEqual(set(expected),set(assets))
        prior = {r['filename']:r['sha256'] for r in read_json(ROOT/'docs/v0.11/verification.json')['files']}
        current = self.editions['ui-art']
        self.assertEqual(181,len(current))
        self.assertEqual({assets['attention-exclamation']['filename']},{n for n,h in prior.items() if current[n]!=h})
        self.assertEqual({a['filename'] for name,a in assets.items() if name!='attention-exclamation'},set(current)-set(prior))
        for name,asset in assets.items():
            self.assertEqual(expected[name],asset['native_rect'])
            self.assertEqual(asset['sha256'],current[asset['filename']])
            self.assertNotIn(asset['filename'],self.editions['fonts'])
            self.assertEqual(asset['master_sha256'],digest((ROOT/asset['master']).read_bytes()))
        self.assertEqual('c40fed8f398dac5eabc549a69e3fd8262851465dfcbceea6335f991bb6767198',assets['dpad']['master_sha256'])
        self.assertEqual('2214e4fed3e641e110c75ae6bfb6f77f6d2bd99d897a9484c28aa547e0183543',assets['large-timing-exclamation']['master_sha256'])
        self.assertEqual({assets['large-timing-exclamation']['filename']:32},self.manifest['asset_scales'])
        self.assertEqual('exclafinal2.png',assets['large-timing-exclamation']['source_filename'])
        self.assertTrue(assets['large-timing-exclamation']['source_master_preserved_byte_for_byte'])
        self.assertFalse(assets['large-timing-exclamation']['source_regenerated'])
        evidence = read_json(ROOT/'docs/evidence/ui-art-rendered-v0.12.json')
        self.assertEqual('passed',evidence['status'])
        self.assertEqual(self.manifest['pack_fingerprint'],evidence['pack_fingerprint'])
        self.assertEqual(0,evidence['changed_pixels_outside_artwork'])
        self.assertEqual(12,len(evidence['samples']))
        self.assertEqual({(name,z) for name in expected for z in [1,2]}, {(s['name'],s['zoom']) for s in evidence['samples']})
        self.assertFalse(evidence['android_device_tested'])

    def test_higher_resolution_artwork_requires_exact_scoped_dimensions(self):
        original_read = read_json
        large = next(iter(self.manifest['asset_scales']))
        font = next(iter(self.editions['fonts']))
        for overrides in [{}, {large:16}, {font:32}, {'unknown.png':32}, {large:0}]:
            broken = copy.deepcopy(self.manifest)
            broken['asset_scales'] = overrides
            def read_override(path):
                return broken if path==ROOT/'verification.json' else original_read(path)
            with self.subTest(overrides=overrides), patch('package_release.read_json',side_effect=read_override):
                with self.assertRaises(ValueError): validate()

    def test_archive_build_is_deterministic(self):
        repeated = build()
        self.assertEqual(self.report['archives'],repeated['archives'])


if __name__ == '__main__':
    unittest.main()
