const { SlashCommandBuilder } = require('@discordjs/builders');
//const { queue, serverQueue } = require('./index.js');
//import queueStuff from './index';
//import queue from './index';
const { queue } = require('../queueMap.js');
const wait = require('util').promisify(setTimeout);

const { joinVoiceChannel } = require('@discordjs/voice');

const DJS = require('@discordjs/voice');
// function getConnection() { return DJS.getVoiceConnection(000000000000000000); }
// function getPlayer() { getConnection.state.subscription?.player; }

const { IntegrationApplication } = require('discord.js');
const { createAudioPlayer, createAudioResource, StreamType, AudioPlayerStatus } = require('@discordjs/voice');
const playdl = require('play-dl');
const { join } = require('node:path');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('play')
		.setDescription('Plays a song.')
        .addStringOption(option => option.setName('song').setDescription('Enter the song name.').setRequired(true)),
	async execute(interaction) {
        const arg1 = interaction.options.getString("song");
        const voiceChannel = interaction.member.voice.channel;
        var newQueue = false;

        function serverQueue() { return queue.get(interaction.guildId); }
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION
        // WAIT FUNCTION \/
        // await wait(5000); milliseconds

        console.log("Play command used: " + arg1);
        
        
        // IF USER IS NOT IN VOICE CHANNEL
        if(!voiceChannel){
            await interaction.reply({content:":x: Please join a voice channel before playing.", ephemeral:false});
            return;
        }

        // IF BOT DOES NOT HAVE PERMISSION TO JOIN VOICE CHANNEL
        if(!voiceChannel.joinable){
            await interaction.reply({content:":x: I do not have permission to join this voice channel.", ephemeral:false});
            return;
        }

        // IF NO SONG ARGUMENT AND BOT NOT IN CHANNEL (only activates if arg1 not required, since arg1 can only be empty if not required)
        if (!arg1 && !serverQueue()){
            await interaction.reply({content:":x: You need to specify a song for the bot to join.", ephemeral:false});
            return;
        }
        
        
        // CREATE QUEUE
        if (!serverQueue()){
            newQueue = true;
            const queueDetails = {
                textChannel: interaction.channel,
                voiceChannel: interaction.member.voice.channel,
                connection: null,
                songs: [],
                volume: 5,
                playing: false,
                loop: "off",
            }
            queue.set(interaction.guildId, queueDetails);
            
            
            
            // JOIN VOICE CHANNEL
            const connection = joinVoiceChannel({
                channelId: voiceChannel.id,
                guildId: voiceChannel.guild.id,
                adapterCreator: voiceChannel.guild.voiceAdapterCreator,
            });
            serverQueue().connection = connection;

        }
        // ALLOWS BOT TO BE PULLED TO DIFFERENT CHANNEL
        if (voiceChannel.id != serverQueue().connection.channelId){
            const connection = joinVoiceChannel({
                channelId: voiceChannel.id,
                guildId: voiceChannel.guild.id,
                adapterCreator: voiceChannel.guild.voiceAdapterCreator,
            });
            serverQueue().connection = connection;
            serverQueue().voiceChannel = interaction.member.voice.channel;
        }
        
        // IF LINK
        if((arg1.startsWith('https') || arg1.startsWith('http') || arg1.startsWith('www') || arg1.startsWith('youtube') || arg1.startsWith('youtu.be')) && playdl.yt_validate(arg1) === 'video'){
            var videoInfo = await playdl.video_basic_info(arg1);
            songInfo = {
                title: videoInfo.video_details.title,
                url: videoInfo.video_details.url,
                durationSec: videoInfo.video_details.durationInSec,
                durationRaw: videoInfo.video_details.durationRaw,
                member: interaction.member,
                tim: false,
            }
            serverQueue().songs.push(songInfo);
        // IF PLAYLIST
        }else if((arg1.startsWith('https') || arg1.startsWith('http') || arg1.startsWith('www') || arg1.startsWith('youtube') || arg1.startsWith('youtu.be')) && playdl.yt_validate(arg1) === 'playlist') {
            const playlist = await playdl.playlist_info(arg1, { incomplete : true });

            

            const playlistSongs = await playlist.all_videos();

            // ADD EACH SONG TO PLAYLIST
            for (i = 0; i < playlistSongs.length; i++){
                song = {
                    title: playlistSongs[i].title,
                    url: playlistSongs[i].url,
                    member: interaction.member,
                }
                serverQueue().songs.push(song);
            }
            songInfo = {
                title: playlist.title,
                url: playlist.url,
                member: interaction.member,
                tim: false,
            }

        // IF TIM SONG
        } else if (arg1.toLowerCase().startsWith("tim ")){
            if (arg1.toLowerCase() == "tim apple"){
                
                songInfo = {
                    title: "Applebottom Jeans - REDACTED",
                    url: "https://example.invalid/custom-track.mp3",
                    member: interaction.member,
                    tim: true,
                }
                serverQueue().songs.push(songInfo);
            }


        // ELSE (SEARCH TERM)
        } else{
            const searchResults = await playdl.search(arg1, { limit : 1 });

            // IF NO RESULTS FOUND
            if (searchResults.length < 1){
                await interaction.reply({content:":x: No results found. Try a different search term.", ephemeral:false});
                return;
            }
            songInfo = {
                title: searchResults[0].title,
                url: searchResults[0].url,
                member: interaction.member,
                tim: false,
            }
            serverQueue().songs.push(songInfo);
        }
        
        var currentSong = {
            title: songInfo.title,
            url: songInfo.url,
            member: songInfo.member,
            tim: songInfo.tim,
        }

        const connection = serverQueue().connection;


        

        // PLAYS SONG
        async function playSequence(){
            player = createAudioPlayer();
            module.exports = {
                player,
            }

            currentSong = serverQueue().songs[0];
            var resource;
            if (currentSong.tim == true){
                resource = createAudioResource(join(__dirname, '../Tim_Apple.mp3'), { inlineVolume: true });
                console.log("tim apple");
            }else{
                let stream = await playdl.stream(currentSong.url);
                console.log(currentSong.url);
                resource = createAudioResource(stream.stream, {inputType: stream.type, inlineVolume: true});
                
            }
            resource.volume.setVolume(1);

            connection.subscribe(player);
            player.play(resource);

            player.on('error', error => {
                console.error(error);
            });
            
            serverQueue().playing = true;
            console.log("Playing " + currentSong.title);
        }

        // IF NOT IN VOICE CHANNEL
        if(newQueue){
            await interaction.reply({content:"Searched: `" + arg1 + "`\nPlaying:\n\n`" + currentSong.title + "` (" +  currentSong.url + ")", ephemeral:false});
            
            function check() {
                // WHEN SONG STOPS PLAYING
                player.on(AudioPlayerStatus.Idle, () => {
                    console.log('song over!');
                    // IF LOOP IS ON 'QUEUE' MODE, BRING CURRENT SONG TO END OF QUEUE AND PLAY NEXT SONG
                    if(queue.get(interaction.guildId).loop == "queue"){
                        queue.get(interaction.guildId).songs.push(serverQueue().songs.shift());
                        console.log("qloop???");
                        playSequence();
                        check();
                    // IF LOOP IS ON 'SONG' MODE, REPLAY CURRENT SONG
                    }else if(queue.get(interaction.guildId).loop == "song"){
                        console.log("sloop???");
                        playSequence();
                        check();
                    
                    // IF LOOP IS OFF, PLAY NEXT SONG
                    }else{
                        queue.get(interaction.guildId).songs.shift();
                        if (serverQueue().songs.length > 0){
                            playSequence();
                            check();
                        // IF QUEUE EMPTY, SET PLAYING TO FALSE AND END SCRIPT
                        }else{
                            queue.get(interaction.guildId).playing = false;
                            queue.get(interaction.guildId).songs = [];
                        }
                    }
                });
            }


            playSequence();
            check();
            

                
                
        
        // IF IN VOICE CHANNEL WITH SONGS IN QUEUE
        }else if(serverQueue().songs.length > 1){
            await interaction.reply({content: "Searched: `" + arg1 + "`\nAdded to queue:\n\n`" + currentSong.title + "` (" + currentSong.url + ")\n\nPosition **" + (serverQueue().songs.length - 1) + "** in queue.", ephemeral:false});
            
            
            return;

        // IF IN VOICE CHANNEL WITH EMPTY QUEUE
        }else{
            await interaction.reply({content:"Searched: `" + arg1 + "`\nPlaying:\n\n`" + currentSong.title + "` (" +  currentSong.url + ")", ephemeral:false});
            
            playSequence();
        }
            

        
        
	},
};
