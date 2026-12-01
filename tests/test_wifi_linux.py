"""NetworkManager adapter contracts; every system command is stubbed."""
import os
import tempfile
import unittest
from unittest.mock import patch

from chatnet import wifi_linux as wifi
from chatnet.wifi_common import WifiError

IFACE = "wlan0"
SSID = "Synthetic:网\\Fi"
BSSID = "02:00:00:00:10:01"
UUID = "11111111-2222-4333-8444-555555555555"
SECRET = "synthetic-private-password"


def escape(value):
    return value.replace("\\", "\\\\").replace(":", "\\:")


def device_output(*, state=100, managed="yes", interface=IFACE, name="Saved:profile", identifier=UUID):
    return "\n".join(map(escape, [interface, "wifi", managed, str(state) + " (state)", name, identifier])) + "\n"


def profile_output(*, name="Saved:profile", identifier=UUID, interface=IFACE, ssid=SSID,
                   bssid="", security="wpa-psk", mode="infrastructure", flags="2"):
    values=[name,identifier,interface,ssid,bssid,security,mode,flags]
    # Real NM 1.36 omits 802-1x.password-flags when no 802.1X setting exists.
    return "\n".join(key+":"+value for key,value in zip(wifi._PROFILE_FIELDS,values))+"\n"


def ap_output(*, active=True, ssid=SSID, bssid=BSSID, security="WPA2", signal="80"):
    return ":".join(map(escape, ["*" if active else " ", ssid, bssid, "6", "2437 MHz", signal, security])) + "\n"


def saved(**changes):
    item = {"backend": "networkmanager", "interface": IFACE, "profile": "Saved:profile", "uuid": UUID,
            "ssid": SSID, "bssid": None, "security": "wpa-psk", "mode": "infrastructure", "secret_flags": 2}
    return dict(item, **changes)


def snapshot(*, connected=False, identifier=UUID, ssid=SSID, bssid=BSSID):
    return {"backend": "networkmanager", "interface": IFACE, "connected": connected,
            "profile": "Saved:profile" if connected else None,
            "profile_uuid": identifier if connected else None,
            "ssid": ssid if connected else None, "bssid": bssid if connected else None,
            "state_code": 100 if connected else 30}


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.platform = patch.object(wifi.sys, "platform", "linux")
        self.tool = patch.object(wifi.shutil, "which", return_value="/usr/bin/nmcli")
        self.platform.start(); self.tool.start()
        self.addCleanup(self.platform.stop); self.addCleanup(self.tool.stop)

    def test_unsupported_platform_and_missing_tool_never_run(self):
        with patch.object(wifi.sys, "platform", "darwin"), patch.object(wifi, "run_command") as run:
            self.assertFalse(wifi.capabilities()["available"])
            self.assertEqual(wifi.capabilities()["error_code"], "unsupported_platform")
            run.assert_not_called()
        with patch.object(wifi.shutil, "which", return_value=None), patch.object(wifi, "run_command") as run:
            self.assertEqual(wifi.capabilities()["error_code"], "backend_unavailable")
            run.assert_not_called()

    def test_nm_exit_mapping_preserves_safe_returncode(self):
        for status, expected in [(3,"command_timeout"),(8,"backend_unavailable"),(10,"not_found"),(4,"command_failed")]:
            error=WifiError("command_failed","fixed safe message");error.returncode=status
            with patch.object(wifi,"run_command",side_effect=error), self.assertRaises(WifiError) as caught:
                wifi.interfaces()
            self.assertEqual(caught.exception.code,expected)
            self.assertEqual(caught.exception.returncode,status)

    def test_interfaces_filter_ethernet_and_unmanaged_wifi(self):
        table="eth0:ethernet:connected:wired\nwlan0:wifi:connected:Saved\\:profile\nwlan1:wifi:unmanaged:\n"
        with patch.object(wifi,"run_command",side_effect=[table,device_output(),device_output(interface="wlan1",managed="no")]) as run:
            result=wifi.interfaces()
        self.assertEqual([item["interface"] for item in result],[IFACE])
        self.assertTrue(result[0]["managed"])
        self.assertTrue(result[0]["available"])
        self.assertEqual(run.call_args.kwargs["env"]["LC_ALL"],"C")

    def test_unavailable_managed_radio_is_not_operational_capability(self):
        with patch.object(wifi,"run_command",side_effect=["wlan0:wifi:unavailable:\n",device_output(state=20)]):
            result=wifi.capabilities()
        self.assertFalse(result["available"]);self.assertEqual(result["operations"],[])

    def test_scan_decodes_colons_backslashes_unicode_and_hidden_rows(self):
        with patch.object(wifi,"run_command",side_effect=[device_output(state=30),ap_output(active=False)+ap_output(ssid="",bssid="02:00:00:00:10:02")]) as run:
            aps=wifi.scan(IFACE)
        self.assertEqual(aps[0]["ssid"],SSID)
        self.assertEqual(aps[0]["bssid"],BSSID)
        self.assertEqual(aps[0]["frequency_mhz"],2437)
        self.assertIsNone(aps[1]["ssid"])
        self.assertIn("auto",run.call_args.args[0])

    def test_scan_exact_filter_and_invalid_output(self):
        with patch.object(wifi,"run_command",side_effect=[device_output(),ap_output()+ap_output(ssid="Other")]):
            self.assertEqual(len(wifi.scan(IFACE,SSID)),1)
        for malformed in ["*:truncated\n",ap_output(signal="101"),ap_output(bssid="ff:ff:ff:ff:ff:ff")]:
            with patch.object(wifi,"run_command",side_effect=[device_output(),malformed]), self.assertRaises(WifiError) as caught:
                wifi.scan(IFACE)
            self.assertEqual(caught.exception.code,"invalid_output")

    def test_status_uses_cached_active_ap_and_never_reads_secrets(self):
        with patch.object(wifi,"run_command",side_effect=[device_output(),ap_output()]) as run:
            result=wifi.status(IFACE)
        self.assertTrue(result["connected"]);self.assertEqual(result["ssid"],SSID)
        self.assertEqual(result["bssid"],BSSID)
        self.assertEqual(result["identity_visibility"],"visible")
        self.assertIn("no",run.call_args.args[0])
        self.assertNotIn("--show-secrets",repr(run.call_args_list))

    def test_status_disconnected_and_connected_with_partial_identity(self):
        with patch.object(wifi,"run_command",return_value=device_output(state=30)) as run:
            self.assertFalse(wifi.status(IFACE)["connected"]);self.assertEqual(run.call_count,1)
        with patch.object(wifi,"run_command",side_effect=[device_output(),"",profile_output()]):
            result=wifi.status(IFACE)
        self.assertTrue(result["connected"]);self.assertEqual(result["identity_visibility"],"partial")
        self.assertEqual(result["ssid"],SSID);self.assertIsNone(result["bssid"])

    def test_profiles_exclude_other_interface_and_nonwifi_without_secrets(self):
        table="Saved\\:profile:"+UUID+":802-11-wireless:wlan0\nElse:other-uuid:802-11-wireless:wlan1\nWired:eth-uuid:802-3-ethernet:eth0\n"
        with patch.object(wifi,"run_command",side_effect=[device_output(),table,profile_output(),profile_output(identifier="other-uuid",interface="wlan1")]) as run:
            result=wifi.profiles(IFACE)
        self.assertEqual(len(result),1);self.assertEqual(result[0]["profile"],"Saved:profile")
        self.assertEqual(result[0]["secret_flags"],2);self.assertTrue(result[0]["active"])
        rendered=repr(run.call_args_list)
        self.assertNotIn("--show-secrets",rendered)
        self.assertNotIn("802-11-wireless-security.psk,",rendered)
        self.assertNotIn("802-1x.password,",rendered)

    def test_open_profile_omits_security_settings_and_preserves_literal_text(self):
        raw=profile_output(security="").splitlines()
        raw=[line for line in raw if not line.startswith("802-11-wireless-security.")]
        with patch.object(wifi,"run_command",return_value="\n".join(raw)+"\n"):
            item=wifi._profile(UUID)
        self.assertEqual(item["ssid"],SSID)
        self.assertEqual(item["profile"],"Saved:profile")
        self.assertEqual(item["security"],"");self.assertEqual(item["secret_flags"],0)

    def test_argument_validation_precedes_any_system_call(self):
        for kwargs in [{"interface":"wlan0;bad"},{"interface":IFACE,"ssid":"bad\nssid"},
                       {"interface":IFACE,"timeout":0},{"interface":IFACE,"timeout":float("nan")},
                       {"interface":IFACE,"bssid":"ff:ff:ff:ff:ff:ff"}]:
            arguments={"ssid":SSID,**kwargs}
            with patch.object(wifi,"run_command") as run,self.assertRaises(WifiError):
                wifi.connect(**arguments)
            run.assert_not_called()

    def test_profile_iteration_exhausts_total_connect_budget_before_activation(self):
        clock=[0.0]
        table="One:"+UUID+":802-11-wireless:wlan0\nTwo:other-id:802-11-wireless:wlan0\n"
        responses=[device_output(state=30),device_output(state=30),table,profile_output()]
        commands=[]
        def native(argv,**kwargs):
            commands.append(argv)
            if len(commands)==4:self.assertLessEqual(kwargs["timeout"],1)
            clock[0]+=5
            return responses[len(commands)-1]
        with patch.object(wifi.time,"monotonic",side_effect=lambda:clock[0]),patch.object(wifi,"run_command",side_effect=native),self.assertRaises(WifiError) as caught:
            wifi.connect(IFACE,ssid=SSID,timeout=1)
        self.assertEqual(caught.exception.code,"command_timeout")
        self.assertEqual(len(commands),4)
        self.assertFalse(any("up" in argv or "add" in argv for argv in commands))

    def test_read_only_budget_is_shared_by_nested_calls_and_context_resets(self):
        clock=[0.0]
        def native(argv,**kwargs):
            clock[0]=31
            return "wlan0:wifi:connected:Saved\n"
        with patch.object(wifi.time,"monotonic",side_effect=lambda:clock[0]),patch.object(wifi,"run_command",side_effect=native) as run,self.assertRaises(WifiError) as caught:
            wifi.interfaces()
        self.assertEqual(caught.exception.code,"command_timeout");self.assertEqual(run.call_count,1)
        self.assertIsNone(wifi._DEADLINE.get())

    def test_expired_connect_budget_still_cleans_only_created_uuid_with_fresh_grace(self):
        clock=[0.0];commands=[]
        original=WifiError("command_timeout","synthetic safe activation timeout")
        def native(argv,**kwargs):
            commands.append(argv)
            if "delete" in argv:
                self.assertEqual(argv[-2:],["uuid",UUID])
                self.assertGreater(kwargs["timeout"],0);self.assertLessEqual(kwargs["timeout"],10)
                return ""
            if "up" in argv:
                clock[0]=100
                raise original
            if "show" in argv and "connection" in argv:return ""
            if "list" in argv:return ap_output(active=False)
            if "add" in argv:return ""
            return device_output(state=30,name="",identifier="")
        with patch.object(wifi.time,"monotonic",side_effect=lambda:clock[0]),patch.object(wifi,"run_command",side_effect=native),patch.object(wifi.uuid,"uuid4",return_value=UUID),patch.object(wifi,"_secret_file") as secret:
            secret.return_value.__enter__.return_value=("/proc/self/fd/42",(42,))
            with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,ssid=SSID,password=SECRET,timeout=1)
        self.assertIs(caught.exception,original)
        self.assertTrue(any("delete" in argv for argv in commands))
        self.assertFalse(getattr(caught.exception,"created_profile_cleanup_failed",False))
        self.assertIsNone(wifi._DEADLINE.get())


class ConnectTests(unittest.TestCase):
    def setUp(self):
        self.patchers=[patch.object(wifi,"_device",return_value={}),patch.object(wifi,"profiles",return_value=[saved()]),
                       patch.object(wifi,"status",side_effect=[snapshot(),snapshot(connected=True)]),patch.object(wifi,"_nmcli",return_value="")]
        self.device,self.profiles,self.status,self.nm=[p.start() for p in self.patchers]
        for p in self.patchers:self.addCleanup(p.stop)

    def test_existing_profile_activation_is_explicit_and_never_modified(self):
        result=wifi.connect(IFACE,profile=UUID,bssid=BSSID)
        self.assertEqual(result["status"],"connected");self.assertFalse(result["profile_created"])
        argv=self.nm.call_args.args[0]
        self.assertEqual(argv[:4],["--wait","30","connection","up"])
        self.assertIn("ifname",argv);self.assertIn(BSSID,argv)
        self.assertNotIn("modify",argv);self.assertNotIn("delete",repr(self.nm.call_args_list))

    def test_profile_selector_reuses_only_system_credentials(self):
        with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,profile=UUID,password=SECRET)
        self.assertEqual(caught.exception.code,"invalid_input");self.nm.assert_not_called()

    def test_existing_persistent_secret_policy_rejects_new_password(self):
        self.profiles.return_value=[saved(secret_flags=0)]
        with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,ssid=SSID,password=SECRET)
        self.assertEqual(caught.exception.code,"secret_policy_conflict")
        self.nm.assert_not_called();self.status.assert_not_called()

    def test_already_connected_does_not_validate_supplied_password(self):
        self.status.side_effect=None;self.status.return_value=snapshot(connected=True)
        result=wifi.connect(IFACE,ssid=SSID,password=SECRET)
        self.assertEqual(result["status"],"already_connected")
        self.assertFalse(result["password_verification_performed"]);self.nm.assert_not_called()

    def test_duplicate_profiles_require_uuid_and_wrong_bssid_is_rejected(self):
        self.profiles.return_value=[saved(),saved(uuid="other")]
        with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,ssid=SSID)
        self.assertEqual(caught.exception.code,"ambiguous_target")
        self.profiles.return_value=[saved(bssid="02:00:00:00:10:02")]
        with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,profile=UUID,bssid=BSSID)
        self.assertEqual(caught.exception.code,"invalid_input");self.nm.assert_not_called()

    def test_new_profile_is_memory_only_not_saved_and_reuses_existing_next_time(self):
        self.profiles.return_value=[]
        with patch.object(wifi,"scan",return_value=[{"security":"WPA2","bssid":BSSID}]),patch.object(wifi.uuid,"uuid4",return_value=UUID),patch.object(wifi,"_secret_file") as secret:
            secret.return_value.__enter__.return_value=("/proc/self/fd/42",(42,))
            result=wifi.connect(IFACE,ssid=SSID,password=SECRET)
        self.assertEqual(result["status"],"connected");self.assertTrue(result["profile_created"])
        add=self.nm.call_args_list[0].args[0]
        self.assertIn("save",add);self.assertEqual(add[add.index("save")+1],"no")
        self.assertEqual(add[add.index("autoconnect")+1],"no")
        self.assertEqual(add[add.index("802-11-wireless-security.psk-flags")+1],"2")
        self.assertNotIn(SECRET,repr(self.nm.call_args_list))
        self.profiles.return_value=[saved()];self.status.side_effect=[snapshot(),snapshot(connected=True)];self.nm.reset_mock()
        wifi.connect(IFACE,ssid=SSID)
        self.assertEqual(self.nm.call_count,1);self.assertNotIn("add",self.nm.call_args.args[0])

    def test_new_failure_deletes_only_own_uuid_and_retains_original_safe_error(self):
        self.profiles.return_value=[]
        original=WifiError("command_failed","activation failed safely")
        self.nm.side_effect=["",original,WifiError("permission_denied","cleanup denied safely")]
        with patch.object(wifi,"scan",return_value=[{"security":"WPA2","bssid":BSSID}]),patch.object(wifi.uuid,"uuid4",return_value=UUID),patch.object(wifi,"_secret_file") as secret:
            secret.return_value.__enter__.return_value=("/proc/self/fd/42",(42,))
            with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,ssid=SSID,password=SECRET)
        self.assertIs(caught.exception,original)
        self.assertTrue(caught.exception.created_profile_cleanup_failed)
        self.assertEqual(self.nm.call_args.args[0],["--wait","5","connection","delete","uuid",UUID])
        self.assertNotIn(SECRET,str(caught.exception))

    def test_existing_failure_does_not_delete_any_profile(self):
        self.nm.side_effect=WifiError("command_timeout","safe timeout")
        with self.assertRaises(WifiError):wifi.connect(IFACE,profile=UUID)
        self.assertEqual(self.nm.call_count,1)

    def test_wrong_after_identity_is_failure_not_success(self):
        self.status.side_effect=[snapshot(),snapshot(connected=True,bssid="02:00:00:00:10:02")]
        with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,profile=UUID,bssid=BSSID)
        self.assertEqual(caught.exception.code,"verification_failed")

    def test_new_enterprise_unsupported_open_requires_explicit_and_no_downgrade(self):
        self.profiles.return_value=[]
        for summary,extra,code in [("WPA2 802.1X",{},"unsupported_security"),("",{},"open_confirmation_required"),
                                   ("WPA2",{"open_network":True},"invalid_input"),("WPA2",{},"credentials_required")]:
            with patch.object(wifi,"scan",return_value=[{"security":summary,"bssid":BSSID}]),self.assertRaises(WifiError) as caught:
                wifi.connect(IFACE,ssid=SSID,**extra)
            self.assertEqual(caught.exception.code,code)
        self.nm.assert_not_called()

    def test_infrastructure_only_even_if_already_active(self):
        self.profiles.return_value=[saved(mode="ap")]
        with self.assertRaises(WifiError) as caught:wifi.connect(IFACE,profile=UUID)
        self.assertEqual(caught.exception.code,"unsupported_security");self.nm.assert_not_called()

    def test_disconnect_only_selected_interface_and_verifies_state(self):
        self.status.side_effect=None;self.status.return_value=snapshot()
        result=wifi.disconnect(IFACE)
        self.assertEqual(result["status"],"disconnected")
        self.assertEqual(self.nm.call_args.args[0],["--wait","15","device","disconnect",IFACE])
        self.status.return_value=snapshot(connected=True)
        with self.assertRaises(WifiError) as caught:wifi.disconnect(IFACE)
        self.assertEqual(caught.exception.code,"verification_failed")


class SecretTransportTests(unittest.TestCase):
    def test_password_is_only_inside_private_fd_and_fd_closes_on_failure(self):
        # Local tests use an unlinked anonymous temporary fd to emulate Linux memfd.
        owned=[]
        def fake_memfd(_name,_flags):
            file=tempfile.TemporaryFile();fd=os.dup(file.fileno());file.close();owned.append(fd);return fd
        with patch.object(wifi.os,"memfd_create",fake_memfd,create=True),patch.object(wifi.os,"MFD_CLOEXEC",1,create=True),patch.object(wifi.os.path,"isdir",return_value=True):
            with self.assertRaises(WifiError):
                with wifi._secret_file(SECRET,"802-11-wireless-security.psk") as (path,fds):
                    self.assertEqual(path,"/proc/self/fd/"+str(fds[0]))
                    self.assertEqual(os.fstat(fds[0]).st_mode & 0o777,0o600)
                    self.assertEqual(os.read(fds[0],4096).decode(),"802-11-wireless-security.psk:"+SECRET+"\n")
                    raise WifiError("command_failed","safe failure")
        with self.assertRaises(OSError):os.fstat(owned[0])

    def test_password_newline_rejected_and_missing_transport_fails_closed(self):
        with self.assertRaises(WifiError):wifi._validate_password("a-password\nnext","wpa-psk")
        with patch.object(wifi.os.path,"isdir",return_value=False),self.assertRaises(WifiError) as caught:
            with wifi._secret_file(SECRET,"802-11-wireless-security.psk"):pass
        self.assertEqual(caught.exception.code,"unsupported_backend")


if __name__ == "__main__":
    unittest.main()
