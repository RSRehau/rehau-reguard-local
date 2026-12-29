# 0.1.1 – IP reconfiguration

- Change a device's private IPv4 address in place via the config entry menu, without deleting the entry.
- Preserve existing config entry, device and entity identifiers, names and options.
- Verify the independently confirmed LPRG identifier using read-only responses before saving. Reject conflicting hosts, legacy IP reservations and known device identities, including pending setup bindings.
- Refresh the integration automatically after saving; a failed reload retains the verified address and reports failure, rather than contacting an old potentially reassigned IP.
- For identity-bound devices, require matching identity on polling and manual command preflight/readback.
- No new entities, actions or device write routes. Existing manual administrator confirmation requirements remain.
- Validation: final 0.1.1 tested in a Home Assistant VirtualBox simulator environment. 23 original entities retained; 9/9 registry checks at both IPs; round-trip IP changes and occupied-IP rejection with two distinct simulated identities verified; both simulated entries and other REHAU configuration fingerprints unchanged after the rejected change. Pressure history remained visible (5-minute aggregation). 96 integration and 12 separate simulator-harness offline tests passed. No new real-device write tests. See README for identity and firmware limitations.

# 0.1.0 – Initial public version
- RC2: 10 successful checks, temporary deactivation failed; valve open/close confirmed in both presence modes.
- RC3: 13/13 real-device checks, including temporary deactivation/reactivation in both modes; configuration unchanged.
- 0.1.0: only runtime version identifiers changed; 51 offline tests passed using mocked device and HA APIs. Python compilation passed. Mock import warnings remain. No additional real-device write test was performed on the final package; the tested runtime behavior was unchanged.
- Public package excludes private reports, Windows scripts and project-specific addresses. Synthetic addresses in offline tests are intentional.
- Public source preparation: MIT license, repository links, Marketplace metadata and local icon files added. Marketplace installation and configuration retention confirmed; fresh setup after removing the integration entry, entering the device IP and reading sensors confirmed by the tester on 23 December 2026. Icon displayed. Public catalog listing was pending at initial release.
