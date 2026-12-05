<img width="791" height="253" alt="splash" src="https://github.com/user-attachments/assets/33e4060b-9795-43ff-a31e-c2834a750371" />
  
# Portal 2 Source

An archival mirror of the leaked Portal 2 / Source engine development tree. This archive contains 16,768 files, approximately 2.43 GB uncompressed.

## What's in here

- Portal and Portal 2 client, server, and shared gameplay code under `game/`.
- Source engine components, including rendering, networking, audio, particles, and scripting.
- Hammer editor source, Valve Project Creator (VPC) scripts, development tools, and precompiled libraries.
- Code directories for some other projects, including `ep3`, `sob`, `cstrike2`, `dota`, `infested`, and `swarm`.

The presence of another project's directory does not establish that its complete source is included. This snapshot has not been built or verified as complete by this repository's maintainer.

## Where this came from

I found the link floating around on a [Reddit post by u/D4rkNFS on r/Portal](https://www.reddit.com/r/Portal/comments/1y95i9j/portal_2_source_code_leak/) and the comments claim that someone joined a Discord server and shared a GoFile link to an archive named `portal2_src`. Gabe Follower, a well known fella posted [about the leak to Twitter](https://x.com/gabefollower/status/2127367988990919013) including screenshots which adds to the credibility of the claim. I have personally verified that the details of the screenshots (file sizes and contents) match this repo 1 to 1.

While we may likely not know 100% that this is 100% legit, the evidence is strong enough to warrant archiving it here for posterity.

## Grab a copy yourself

One of the libraries is stored with [Git LFS](https://git-lfs.com/) due to its large size. With Git LFS installed:

```sh
git lfs install
git clone https://github.com/3kh0/portal-2.git
```

You can also use the [GitHub download ZIP](https://github.com/3kh0/portal-2/archive/refs/heads/main.zip) function to grab a copy.

## Legal

Original code and assets belong to Valve and their respective authors. This is an unofficial archive for educational purposes only. Any existing copyright and license notices are included.