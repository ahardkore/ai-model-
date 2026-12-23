"""Discovery scope and authenticated health checks, with synthetic network calls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, MagicMock, patch

from cluster_client import WorkerConnectionError
from network_workers import scope, scan, check


class Discovery(unittest.TestCase):
    def test_private_small_scope_only(self):
        for cidr in ('0.0.0.0/0','8.8.8.0/24','10.0.0.0/8','192.168.1.1/24','::1/128','169.254.0.0/24'):
            with self.assertRaises(ValueError):scope(cidr,8091)
        self.assertEqual(str(scope('192.168.1.0/24',8091)),'192.168.1.0/24')
        for port in (0,65536,True,'8091'):
            with self.assertRaises(ValueError):scope('127.0.0.1/32',port)

    def test_scan_sends_no_application_data(self):
        connection=MagicMock()
        with patch('network_workers.socket.create_connection',return_value=connection) as connect:
            result=scan('127.0.0.1/32',8091)
        connect.assert_called_once_with(('127.0.0.1',8091),timeout=0.4)
        connection.send.assert_not_called();connection.sendall.assert_not_called()
        self.assertEqual(result['checked'],1)
        self.assertEqual(result['candidates'][0]['state'],'open')
        self.assertIn('unverified',result['candidates'][0]['message'])

    def test_closed_port_not_labeled_verified_offline(self):
        with patch('network_workers.socket.create_connection',side_effect=ConnectionRefusedError):
            result=scan('127.0.0.1/32')
        self.assertEqual(result['candidates'],[])


class RegisteredChecks(unittest.TestCase):
    def test_absent_inventory_makes_no_requests(self):
        with TemporaryDirectory() as folder,patch('cluster_client.Cluster') as cluster:
            self.assertEqual(check(folder)['workers'],[])
            cluster.assert_not_called()

    def test_read_only_monitor_reports_capabilities_and_precise_errors(self):
        with TemporaryDirectory() as folder:
            (Path(folder)/'cluster.json').write_text('{}')
            cluster=Mock()
            cluster.workers=[{'id':'ready','url':'https://one'},{'id':'busy','url':'https://two'},
                             {'id':'paused','url':'https://three'},{'id':'cert','url':'https://four'},
                             {'id':'auth','url':'https://five'}]
            def request(worker,path,monitor=False):
                self.assertTrue(monitor);self.assertEqual(path,'/v1/capabilities')
                if worker['id'] in ('cert','auth'):
                    raise WorkerConnectionError('certificate' if worker['id']=='cert' else 'authentication','Synthetic problem')
                return dict(protocol=1,busy=worker['id']=='busy',paused=worker['id']=='paused',tests=True,
                            models=['model'],host={'cpus':4,'memory_available_bytes':1024,'secret':'omit'})
            cluster.request.side_effect=request
            with patch('cluster_client.Cluster',return_value=cluster):result=check(folder)
        rows={row['id']:row for row in result['workers']}
        self.assertEqual(rows['ready']['state'],'reachable')
        self.assertEqual(rows['busy']['state'],'busy')
        self.assertEqual(rows['paused']['state'],'paused')
        self.assertEqual(rows['cert']['problem'],'certificate')
        self.assertEqual(rows['auth']['problem'],'authentication')
        self.assertNotIn('secret',rows['ready']['host'])
        self.assertEqual(rows['ready']['models'],['model'])
