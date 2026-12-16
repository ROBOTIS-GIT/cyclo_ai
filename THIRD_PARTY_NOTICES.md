# Third-party source notices

Cyclo AI includes unmodified Python files from [ROBOTIS DynamixelSDK 3.8.4](https://github.com/ROBOTIS-GIT/DynamixelSDK/tree/0b29760ffa81d813bc749cb611a0019938c1e856). The [source inventory](src/cyclo_ai/dynamixel/SDK-UPSTREAM.json) pins each file by SHA-256. The original [Apache-2.0 license](src/cyclo_ai/dynamixel/upstream/LICENSE) and file headers remain intact. The upstream root had no separate NOTICE at that revision.

The portable package resolves the MIT-licensed [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) and other Python dependencies from uv.lock. Platform archives include the wheels' license files and distribution metadata under vendor. See runtime-dependencies.json for installed versions and runtime-requirements.txt for wheel hashes. The pySerial 3.5 wheel omits the full license file, reproduced below from the upstream source distribution.

The DHI/product/framework knowledge inventory records metadata and Git blob identities from the official repositories listed in references/dhi-sources.json. Source reads retain original legal notices; source is fetched on demand rather than bundled wholesale. DHI, dynamixel_interfaces, DynamixelSDK and ros-controls repository licenses/individual notices remain authoritative. Product source provenance and any differing repository license are linked explicitly; no endorsement or license grant for unrelated product assets is implied.

## pySerial 3.5

Copyright (c) 2001-2020 Chris Liechti <cliechti@gmx.net>
All Rights Reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

  * Redistributions of source code must retain the above copyright
    notice, this list of conditions and the following disclaimer.

  * Redistributions in binary form must reproduce the above
    copyright notice, this list of conditions and the following
    disclaimer in the documentation and/or other materials provided
    with the distribution.

  * Neither the name of the copyright holder nor the names of its
    contributors may be used to endorse or promote products derived
    from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

---------------------------------------------------------------------------
Note:
Individual files contain the following tag instead of the full license text.

    SPDX-License-Identifier:    BSD-3-Clause

This enables machine processing of license information based on the SPDX
License Identifiers that are here available: http://spdx.org/licenses/
